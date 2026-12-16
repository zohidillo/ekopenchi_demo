"""The 23:00 daily report with catch-up after the laptop was off or offline.

ensure_deliveries(now) creates one DailyReportDelivery (pending) per day and active recipient; send_pending(api, now)
sends them, oldest first. The pair (report_date, recipient) is unique and a row is marked "sent" right after the
successful send, under a row lock (select_for_update(skip_locked=True)), so two processes never send the same row
and a restart never repeats a report. The only possible duplicate: the process dies between Telegram's "ok" and the
commit — then that one report is sent once more.

A report is computed from the database at send time, so a late report shows the day as it is when it is sent
(documents of that day edited in between change it).
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

import src.core.models as core_models
from src.services.daily_summary import daily_summary, format_daily_report
from src.services.telegram import (
    KIND_BLOCKED, KIND_CHAT_NOT_FOUND, KIND_CONFLICT, KIND_NETWORK, KIND_NO_TOKEN, KIND_SERVER, KIND_TOO_MANY,
    KIND_UNAUTHORIZED,
)

logger = logging.getLogger(__name__)

BATCH_SIZE = 20
LATE_AFTER = timedelta(minutes=60)
MAX_ATTEMPTS = 50  # only for answers that are neither "offline" nor "blocked" (a bad request would repeat forever)
RECIPIENT_REMOVED = "Qabul qiluvchi o'chirilgan"
PERMANENT_KINDS = {KIND_BLOCKED, KIND_CHAT_NOT_FOUND}
STOP_KINDS = {KIND_NETWORK, KIND_SERVER, KIND_TOO_MANY, KIND_UNAUTHORIZED, KIND_CONFLICT, KIND_NO_TOKEN}

Delivery = core_models.DailyReportDelivery
_window_logged = False


def report_time() -> time:
    """settings.DAILY_REPORT_TIME ("HH:MM"); a wrong value falls back to 23:00."""
    try:
        hours, minutes = str(getattr(settings, "DAILY_REPORT_TIME", "23:00")).split(":")
        return time(int(hours), int(minutes))
    except (TypeError, ValueError):
        return time(23, 0)


def catchup_days() -> int:
    try:
        return max(int(getattr(settings, "DAILY_REPORT_CATCHUP_DAYS", 7)), 0)
    except (TypeError, ValueError):
        return 7


def report_moment(day) -> datetime:
    """The aware moment the report of `day` is due (e.g. day 23:00 local)."""
    return timezone.make_aware(datetime.combine(day, report_time()), timezone.get_current_timezone())


def due_dates(now) -> list:
    """The last DAILY_REPORT_CATCHUP_DAYS days before today, plus today once its report time has come."""
    today = timezone.localtime(now).date()
    dates = [today - timedelta(days=offset) for offset in range(catchup_days(), 0, -1)]
    if now >= report_moment(today):
        dates.append(today)
    return dates


def ensure_deliveries(now) -> int:
    """Creates the missing pending rows; returns how many were created.
    No row is made for a day before the bot first ran (TelegramBotState.added_at) or before the recipient was
    added, so the first start and a new recipient do not get a week of old reports."""
    global _window_logged
    dates = due_dates(now)
    if not dates:
        return 0
    if not _window_logged:
        logger.info("Kunlik hisobot: %s dan oldingi kunlar yuborilmaydi (oyna %s kun)", dates[0], catchup_days())
        _window_logged = True

    # a report sent early with "Hozir yuborish" (before that day's report time) is sent again as the full-day one
    early = [row.pk for row in Delivery.objects.filter(report_date__in=dates, status=Delivery.STATUS_SENT)
             .only("pk", "report_date", "sent_at") if row.sent_at and row.sent_at < report_moment(row.report_date)]
    if early:
        Delivery.objects.filter(pk__in=early, status=Delivery.STATUS_SENT).update(
            status=Delivery.STATUS_PENDING, attempts=0, last_error="")

    bot_started = timezone.localtime(core_models.TelegramBotState.load().added_at).date()
    existing = set(Delivery.objects.filter(report_date__in=dates).values_list("report_date", "recipient_id"))
    created = 0
    for recipient in core_models.TelegramRecipient.objects.filter(is_active=True).only("pk", "added_at"):
        first_day = max(bot_started, timezone.localtime(recipient.added_at).date())
        for day in dates:
            if day < first_day or (day, recipient.pk) in existing:
                continue
            with transaction.atomic():
                _, was_created = Delivery.objects.get_or_create(report_date=day, recipient=recipient)
            created += was_created
    return created


@dataclass
class SendOutcome:
    sent: int = 0
    failed: int = 0
    stopped_by: Optional[object] = None  # the Result that made the cycle stop (offline, 429, wrong token...)
    errors: list = field(default_factory=list)


def report_text(day, now, cache) -> str:
    today = timezone.localtime(now).date()
    if day not in cache:
        cache[day] = daily_summary(day)
    late = day < today or now > report_moment(day) + LATE_AFTER
    so_far = day == today and now < report_moment(day)
    return format_daily_report(cache[day], late=late and not so_far, so_far=so_far)


def _recipient_ok(recipient_id, now):
    core_models.TelegramRecipient.objects.filter(pk=recipient_id).update(last_ok_at=now, last_error="",
                                                                         last_error_at=None)


def _recipient_error(recipient_id, text, now):
    core_models.TelegramRecipient.objects.filter(pk=recipient_id).update(last_error=text[:200], last_error_at=now)


def send_pending(api, now) -> SendOutcome:
    """Sends at most BATCH_SIZE pending reports, oldest day first. A blocked recipient fails only its own row;
    offline / Telegram down / 429 / wrong token keep the row pending and stop this cycle."""
    outcome = SendOutcome()
    summaries = {}
    ids = list(Delivery.objects.filter(status=Delivery.STATUS_PENDING)
               .order_by("report_date", "id").values_list("pk", flat=True)[:BATCH_SIZE])
    for pk in ids:
        with transaction.atomic():
            row = (Delivery.objects.select_for_update(skip_locked=True, of=("self",)).select_related("recipient")
                   .filter(pk=pk, status=Delivery.STATUS_PENDING).first())
            if row is None:
                continue  # sent by another process meanwhile, or locked by it right now
            if not row.recipient.is_active:
                row.status, row.last_error = Delivery.STATUS_FAILED, RECIPIENT_REMOVED
                row.save(update_fields=["status", "last_error", "updated_at"])
                outcome.failed += 1
                continue
            result = api.send_message(row.recipient.chat_id, report_text(row.report_date, now, summaries))
            if result.ok:
                row.status, row.sent_at, row.last_error = Delivery.STATUS_SENT, now, ""
                row.save(update_fields=["status", "sent_at", "last_error", "updated_at"])
                _recipient_ok(row.recipient_id, now)
                outcome.sent += 1
                continue
            row.attempts = min(row.attempts + 1, 32767)
            row.last_error = result.message_uz[:200]
            if result.kind in PERMANENT_KINDS or (result.kind not in STOP_KINDS and row.attempts >= MAX_ATTEMPTS):
                row.status = Delivery.STATUS_FAILED
                outcome.failed += 1
                _recipient_error(row.recipient_id, result.message_uz, now)
            row.save(update_fields=["status", "attempts", "last_error", "updated_at"])
            outcome.errors.append(result.kind)
            if result.kind in STOP_KINDS:
                outcome.stopped_by = result
                break
    return outcome


def mark_today_pending(now) -> int:
    """"Hozir yuborish" on the settings page: today's report for every active recipient becomes pending again.
    The bot sends it on its next cycle; the web request itself never talks to Telegram."""
    today = timezone.localtime(now).date()
    count = 0
    for recipient in core_models.TelegramRecipient.objects.filter(is_active=True):
        with transaction.atomic():
            Delivery.objects.update_or_create(
                report_date=today, recipient=recipient,
                defaults={"status": Delivery.STATUS_PENDING, "attempts": 0, "last_error": "", "sent_at": None})
        count += 1
    return count
