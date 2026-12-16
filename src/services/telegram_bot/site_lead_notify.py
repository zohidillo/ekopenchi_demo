"""Site leads in the bot: the message every flagged recipient gets (src/services/site_leads.py writes one
SiteLeadDelivery per recipient) and the edits when the lead's status changes.

The outbox follows customer_notify.py: the bot process sends due rows on every loop cycle, at most BATCH_SIZE,
oldest first. Offline / Telegram down / 429 / a wrong token keep the row pending and stop the pass (the next cycle
tries again, so a lead written while the bot was down arrives when it is back); a recipient who blocked the bot (or a
chat Telegram does not know) gets only his own row marked "blocked"; any other answer is retried after 5, 10, 20,
40 s and fails after MAX_ATTEMPTS (the runner's own backoff numbers: CustomerNotification has no timed retry).
A calculator lead goes as a photo of its drawing (rendered once per lead per pass, never stored) with the text as
the caption; the others as a plain text message. Plain text, no parse mode: Telegram makes the phone clickable.
Logs carry the delivery id and the error kind only: never a name, a phone or a comment."""
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import List, Optional

from django.db import InterfaceError, OperationalError
from django.db.models import Q
from django.utils import timezone

import src.core.models as core_models
from src.services.calculator.render import render_png
from src.services.daily_summary import format_sum
from src.services.telegram import (
    CAPTION_MAX_LENGTH, KIND_BLOCKED, KIND_CHAT_NOT_FOUND, KIND_CONFLICT, KIND_NETWORK, KIND_NO_TOKEN,
    KIND_NOT_MODIFIED, KIND_SERVER, KIND_TOO_MANY, KIND_UNAUTHORIZED,
)
from src.services.telegram_bot import keyboards

logger = logging.getLogger(__name__)

Lead = core_models.SiteLead
Delivery = core_models.SiteLeadDelivery

BATCH_SIZE = 20
MAX_ATTEMPTS = 5  # only for answers that are neither "offline" nor "blocked" (a bad request would repeat forever)
BACKOFF_START, BACKOFF_MAX = 5, 120  # seconds, doubled after every failed attempt
MESSAGE_MAX = 4096
PERMANENT_KINDS = {KIND_BLOCKED, KIND_CHAT_NOT_FOUND}
STOP_KINDS = {KIND_NETWORK, KIND_SERVER, KIND_TOO_MANY, KIND_UNAUTHORIZED, KIND_CONFLICT, KIND_NO_TOKEN}

ERROR_BLOCKED = "Qabul qiluvchi botni bloklagan"
ERROR_NOT_RECIPIENT = "Qabul qiluvchi o'chirilgan yoki arizalar unga yuborilmaydi"
ERROR_DRAWING = "Chizmani tayyorlab bo'lmadi"
NO_PRICE = "Narx aniqlanmagan"
CONFIRM_REJECT = "Ariza #{id} bekor qilinsinmi?"


@dataclass
class LeadOutcome:
    sent: int = 0
    edited: int = 0
    failed: int = 0
    errors: List[str] = field(default_factory=list)
    stopped_by: Optional[object] = None


# ---------- texts ----------

def source_text(lead) -> str:
    if lead.source == Lead.Source.WORK:
        return f"Ish: {lead.work.title}" if lead.work_id else "Ish sahifasi"
    return {Lead.Source.CALCULATOR: "Kalkulyator", Lead.Source.CONTACT: "Aloqa"}.get(lead.source, lead.source)


def status_text(lead) -> str:
    text = lead.get_status_display()
    if lead.status != Lead.Status.NEW and lead.status_changed_by:
        moment = timezone.localtime(lead.status_changed_at).strftime("%H:%M") if lead.status_changed_at else ""
        text += f" — {lead.status_changed_by}" + (f", {moment}" if moment else "")
    return text


def lead_caption(lead, limit=CAPTION_MAX_LENGTH) -> str:
    """The message of a lead (plain text). Over `limit` (1024 for a photo caption) the comment is cut first."""
    head = [f"Saytdan yangi ariza #{lead.pk}", f"Ism: {lead.name}", f"Telefon: {lead.phone}"]
    if lead.construction:
        head.append(f"Model: {lead.model_label}, {lead.size_text()}")
        head.append(f"Taxminiy narx: {format_sum(lead.estimate_price)} so'm" if lead.estimate_price is not None
                    else NO_PRICE)
    tail = [f"Manba: {source_text(lead)}", f"Holati: {status_text(lead)}", f"CRM: {lead.crm_url()}"]
    comment = " ".join(lead.comment.split())
    if not comment:
        return "\n".join(head + tail)[:limit]
    room = limit - len("\n".join(head + tail)) - len("\nIzoh: ")
    if len(comment) > room:
        comment = comment[:max(room - 1, 0)] + "…" if room > 1 else ""
    lines = head + ([f"Izoh: {comment}"] if comment else []) + tail
    return "\n".join(lines)[:limit]


def lead_markup(lead):
    """[Bog'landim] [Bekor] while new, [Kelishildi] [Bekor] when contacted, nothing after that."""
    return keyboards.site_lead(lead.pk, lead.status)


def lead_text(lead, photo):
    return lead_caption(lead, CAPTION_MAX_LENGTH if photo else MESSAGE_MAX)


# ---------- the outbox (bot process only) ----------

def backoff(attempts) -> timedelta:
    return timedelta(seconds=min(BACKOFF_START * 2 ** max(attempts - 1, 0), BACKOFF_MAX))


def due(now):
    """Rows to send now and sent rows whose message must be edited: one query (none when nothing is due)."""
    return list(Delivery.objects.filter(
        Q(status=Delivery.STATUS_PENDING, next_attempt_at__lte=now) | Q(status=Delivery.STATUS_SENT, caption_dirty=True))
        .select_related("lead", "lead__work", "recipient").order_by("next_attempt_at", "id")[:BATCH_SIZE])


def _save(row, *fields):
    row.save(update_fields=list(fields) + ["updated_at"])


def _blocked(row, now, outcome):
    row.status, row.last_error, row.caption_dirty = Delivery.STATUS_BLOCKED, ERROR_BLOCKED, False
    _save(row, "status", "attempts", "last_error", "caption_dirty")
    core_models.TelegramRecipient.objects.filter(pk=row.recipient_id).update(last_error=ERROR_BLOCKED,
                                                                              last_error_at=now)
    outcome.failed += 1


def _failed_attempt(row, error, now, outcome, stop=False):
    row.attempts = min(row.attempts + 1, 32767)
    row.last_error = error[:200]
    if stop:
        row.next_attempt_at = now
    elif row.attempts >= MAX_ATTEMPTS:
        row.status = Delivery.STATUS_FAILED
        outcome.failed += 1
    else:
        row.next_attempt_at = now + backoff(row.attempts)
    _save(row, "status", "attempts", "last_error", "next_attempt_at")


def _send(api, row, drawings, now, outcome):
    """Returns the Result when it stops the pass, else None."""
    lead, recipient = row.lead, row.recipient
    if not (recipient.is_active and recipient.receives_site_leads):
        row.status, row.last_error = Delivery.STATUS_FAILED, ERROR_NOT_RECIPIENT
        _save(row, "status", "last_error")
        outcome.failed += 1
        return None
    photo = bool(lead.construction)
    if photo and lead.pk not in drawings:
        try:
            drawings[lead.pk] = render_png(lead.construction, label=lead.model_label)
        except Exception as error:  # noqa: BLE001 - a broken drawing is a failed attempt, never a stopped bot
            logger.error("Site lead delivery %s: drawing failed (%s)", row.pk, type(error).__name__)
            drawings[lead.pk] = None
    if photo and drawings[lead.pk] is None:
        _failed_attempt(row, ERROR_DRAWING, now, outcome)
        return None
    text, markup = lead_text(lead, photo), lead_markup(lead)
    if photo:
        result = api.send_photo(recipient.chat_id, drawings[lead.pk], text, markup)
    else:
        result = api.send_message(recipient.chat_id, text, markup)
    if result.ok:
        message_id = result.data.get("message_id") if isinstance(result.data, dict) else None
        row.status, row.sent_at, row.last_error, row.caption_dirty = Delivery.STATUS_SENT, now, "", False
        row.message_id = message_id if isinstance(message_id, int) else None
        _save(row, "status", "sent_at", "last_error", "caption_dirty", "message_id")
        core_models.TelegramRecipient.objects.filter(pk=recipient.pk).update(last_ok_at=now, last_error="",
                                                                             last_error_at=None)
        outcome.sent += 1
        return None
    outcome.errors.append(result.kind)
    logger.warning("Site lead delivery %s: not sent (%s)", row.pk, result.kind)
    if result.kind in PERMANENT_KINDS:
        row.attempts = min(row.attempts + 1, 32767)
        _blocked(row, now, outcome)
        return None
    _failed_attempt(row, result.message_uz or result.kind, now, outcome, stop=result.kind in STOP_KINDS)
    return result if result.kind in STOP_KINDS else None


def _edit(api, row, now, outcome):
    """The lead's status changed: edit the sent message (caption or text) and its buttons."""
    lead, chat_id = row.lead, row.recipient.chat_id
    photo = bool(lead.construction)
    text, markup = lead_text(lead, photo), lead_markup(lead)
    if not row.message_id:
        result = None
    elif photo:
        result = api.edit_message_caption(chat_id, row.message_id, text, markup)
    else:
        result = api.edit_message_text(chat_id, row.message_id, text, markup)
    if result is not None and result.kind in STOP_KINDS:
        outcome.errors.append(result.kind)
        return result
    if result is not None and result.kind in PERMANENT_KINDS:
        _blocked(row, now, outcome)
        return None
    # edited, not modified, or too old / deleted ("message can't be edited"): either way the flag is done
    if result is not None and not result.ok and result.kind != KIND_NOT_MODIFIED:
        logger.info("Site lead delivery %s: message not edited (%s)", row.pk, result.kind)
    row.caption_dirty = False
    _save(row, "caption_dirty")
    outcome.edited += 1
    return None


def send_pending_site_leads(api, now) -> LeadOutcome:
    """One pass: new deliveries and caption edits. Never raises except for the database being down (the runner
    reconnects); one broken row is logged by id and skipped."""
    outcome = LeadOutcome()
    drawings = {}
    for row in due(now):
        try:
            if row.status == Delivery.STATUS_SENT:
                stop = _edit(api, row, now, outcome)
            else:
                stop = _send(api, row, drawings, now, outcome)
        except (OperationalError, InterfaceError):
            raise
        except Exception as error:  # noqa: BLE001 - one lead must never stop the bot
            logger.error("Site lead delivery %s failed (%s)", row.pk, type(error).__name__)
            continue
        if stop is not None:
            outcome.stopped_by = stop
            break
    return outcome
