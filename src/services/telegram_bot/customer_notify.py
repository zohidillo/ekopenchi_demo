"""Outgoing messages to linked customers: the waybill PDF of a sale and short debt-change messages.

The web never sends them itself (except the "Telegramga yuborish" button, which tries once and falls back to this
queue): the money change writes a CustomerNotification(pending) inside its own transaction, with the text rendered
right after the change, so a rollback leaves no row and a late delivery still shows the numbers of that moment.
The bot process sends pending rows on every loop cycle (send_pending_customer_notifications), oldest first:
offline / Telegram down / 429 keep them pending, a customer who blocked the bot fails only his own rows, rows older
than 7 days expire. Nothing is queued for a customer who is not linked or has blocked the bot.
"""
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from django.conf import settings
from django.db import transaction

import src.core.models as core_models
from src.services.customer_debt import customer_total_debt
from src.services.daily_summary import format_sum
from src.services.telegram import (
    KIND_BLOCKED, KIND_CHAT_NOT_FOUND, KIND_CONFLICT, KIND_NETWORK, KIND_NO_TOKEN, KIND_SERVER, KIND_TOO_MANY,
    KIND_UNAUTHORIZED, build_waybill_caption,
)
from src.services.telegram_bot import keyboards
from src.services.telegram_bot.daily_report import SendOutcome

logger = logging.getLogger(__name__)

Notification = core_models.CustomerNotification

BATCH_SIZE = 20
EXPIRE_AFTER = timedelta(days=7)
MAX_ATTEMPTS = 5  # only for answers that are neither "offline" nor "blocked" (a bad request would repeat forever)
MESSAGE_MAX = 4096
NOTE_MAX = 200
PERMANENT_KINDS = {KIND_BLOCKED, KIND_CHAT_NOT_FOUND}
STOP_KINDS = {KIND_NETWORK, KIND_SERVER, KIND_TOO_MANY, KIND_UNAUTHORIZED, KIND_CONFLICT, KIND_NO_TOKEN}

REASON_NOT_LINKED = "not_linked"
REASON_BLOCKED = "blocked"
REASON_SWITCHED_OFF = "switched_off"

ERROR_EXPIRED = "Eskirgan: 7 kun ichida yuborib bo'lmadi"
ERROR_UNLINKED = "Haridor botdan uzilgan"
ERROR_BLOCKED = "Haridor botni bloklagan"
ERROR_NO_ORDER = "Yuk xati topilmadi"
ERROR_PDF = "Yuk xatini tayyorlab bo'lmadi"

SWITCHES = ("notify_waybill_on_sale", "notify_payment", "notify_return", "notify_manual_debt")


@dataclass(frozen=True)
class EnqueueResult:
    row: Optional[Notification] = None
    reason: str = ""

    @property
    def ok(self):
        return self.row is not None


# ---------- texts (rendered at event time) ----------

def money(value) -> str:
    return f"{format_sum(value)} so'm"


def balance_sentence(total, label="Qolgan qarzingiz") -> str:
    if total < 0:
        return f"Ortiqcha to'lovingiz: {money(-total)}."
    if total == 0:
        return "Qarzingiz yo'q."
    return f"{label}: {money(total)}."


def _short(text, limit=NOTE_MAX) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def payment_text(payment, total) -> str:
    if payment.old_debt:
        target = "qo'shimcha qarz uchun"
    else:
        order = payment.doc_order
        target = f"{(order.waybill_number or order.pk) if order else '—'} uchun"
    return f"✅ To'lov qabul qilindi: {money(payment.amount)} ({target}). {balance_sentence(total)}"


def return_text(order, returned, debt_cut, money_back, total) -> str:
    parts = [f"↩️ Qaytarish: {order.waybill_number or order.pk} bo'yicha {money(returned)}.",
             f"Qarzdan ayirildi: {money(debt_cut)}."]
    if money_back > 0:
        parts.append(f"Sizga qaytariladigan pul: {money(money_back)}.")
    parts.append(balance_sentence(total))
    return " ".join(parts)


def manual_debt_text(amount, note, debt_date, total, added) -> str:
    head = "➕ Qo'shimcha qarz yozildi" if added else "➖ Qo'shimcha qarz bekor qilindi"
    return (f"{head}: {money(amount)} — {_short(note)} ({debt_date:%d.%m.%Y}). "
            f"{balance_sentence(total, 'Umumiy qarzingiz')}")


def linked_text(customer, total) -> str:
    name = customer.get_full_name or f"Haridor #{customer.pk}"
    return (f"Siz {name} sifatida ulandingiz. {balance_sentence(total, 'Umumiy qarzingiz')}\n"
            "Pastdagi tugmalar: 💰 Qarzim, 🧾 Xaridlarim, 💵 To'lovlarim.")


# ---------- queue ----------

def notify_switches() -> dict:
    """The four switches of TelegramSettings; all on when the settings row does not exist yet."""
    row = core_models.TelegramSettings.objects.filter(singleton_key=1).values(*SWITCHES).first()
    return row or {name: True for name in SWITCHES}


def link_state(customer_id) -> Optional[dict]:
    return core_models.CustomerTelegram.objects.filter(customer_id=customer_id).values(
        "chat_id", "is_blocked").first()


def enqueue_text(customer, kind, text, *, user=None, doc_order=None) -> EnqueueResult:
    """A pending row for a linked, not blocked customer; otherwise nothing and the reason."""
    if getattr(settings, "ERP_DEMO", False):
        return EnqueueResult(reason=REASON_SWITCHED_OFF)
    customer_id = getattr(customer, "pk", customer)
    link = link_state(customer_id) if customer_id else None
    if link is None:
        return EnqueueResult(reason=REASON_NOT_LINKED)
    if link["is_blocked"]:
        return EnqueueResult(reason=REASON_BLOCKED)
    row = Notification.objects.create(customer_id=customer_id, kind=kind, doc_order=doc_order,
                                      text=text[:MESSAGE_MAX], created_by=user)
    return EnqueueResult(row=row)


def enqueue_waybill(order, *, user=None) -> EnqueueResult:
    if not order.customer_id:
        return EnqueueResult(reason=REASON_NOT_LINKED)
    return enqueue_text(order.customer_id, Notification.KIND_WAYBILL, build_waybill_caption(order),
                        user=user, doc_order=order)


def _safely(event, job):
    """A message must never break the money change it follows: any failure is undone (savepoint) and logged
    (event name and error type only), the change itself is kept. Call inside the change's transaction."""
    try:
        with transaction.atomic():
            return job()
    except Exception as error:  # noqa: BLE001
        logger.warning("Haridorga Telegram xabari navbatga qo'yilmadi (%s: %s)", event, type(error).__name__)
        return EnqueueResult(reason=type(error).__name__)


def on_sale_completed(order) -> EnqueueResult:
    """DocOrderService.complete_order(): the waybill PDF goes to the customer (the caption has total, paid, debt)."""
    def job():
        if not notify_switches()["notify_waybill_on_sale"]:
            return EnqueueResult(reason=REASON_SWITCHED_OFF)
        return enqueue_waybill(order)
    return _safely("sale", job)


def on_payment(payment) -> EnqueueResult:
    """A customer payment saved on the web (after the debt row was changed in the same transaction)."""
    def job():
        if not notify_switches()["notify_payment"]:
            return EnqueueResult(reason=REASON_SWITCHED_OFF)
        if link_state(payment.customer_id) is None:
            return EnqueueResult(reason=REASON_NOT_LINKED)
        text = payment_text(payment, customer_total_debt(payment.customer_id))
        return enqueue_text(payment.customer_id, Notification.KIND_PAYMENT, text, user=payment.created_by)
    return _safely("payment", job)


def on_return_completed(order_return, user=None) -> EnqueueResult:
    """complete_order_return(): what was returned, the part taken off the debt and the money given back."""
    def job():
        order = order_return.doc_order
        if order is None or not order.customer_id:
            return EnqueueResult(reason=REASON_NOT_LINKED)
        if not notify_switches()["notify_return"]:
            return EnqueueResult(reason=REASON_SWITCHED_OFF)
        if link_state(order.customer_id) is None:
            return EnqueueResult(reason=REASON_NOT_LINKED)
        returned = order_return.total_sum
        money_back = order_return.return_amount
        text = return_text(order, returned, returned - money_back, money_back, customer_total_debt(order.customer_id))
        return enqueue_text(order.customer_id, Notification.KIND_RETURN, text, user=user)
    return _safely("return", job)


def on_manual_debt(*, customer_id, amount, note, debt_date, total, added, user=None) -> EnqueueResult:
    """create_manual_debt() / delete_manual_debt(); total is the balance right after the change."""
    def job():
        if not notify_switches()["notify_manual_debt"]:
            return EnqueueResult(reason=REASON_SWITCHED_OFF)
        text = manual_debt_text(amount, note, debt_date, total, added)
        return enqueue_text(customer_id, Notification.KIND_MANUAL_DEBT, text, user=user)
    return _safely("manual_debt", job)


# ---------- sending (bot process only) ----------

def has_pending() -> bool:
    return Notification.objects.filter(status=Notification.STATUS_PENDING).exists()


def expire_old(now) -> int:
    return Notification.objects.filter(status=Notification.STATUS_PENDING, created_at__lt=now - EXPIRE_AFTER).update(
        status=Notification.STATUS_FAILED, last_error=ERROR_EXPIRED)


def _fail(row, text, outcome):
    row.status, row.last_error = Notification.STATUS_FAILED, text[:200]
    row.save(update_fields=["status", "attempts", "last_error"])
    outcome.failed += 1


def _deliver(api, row, chat_id):
    """One Telegram call for the row; returns its Result, or None with the row already failed (no order / no PDF)."""
    from src.services.waybill import ensure_waybill_pdf, waybill_file_path

    if row.kind != Notification.KIND_WAYBILL:
        markup = keyboards.customer_menu() if row.kind == Notification.KIND_LINKED else None
        return api.send_message(chat_id, row.text, markup)
    order = row.doc_order
    if order is None or not order.is_completed:
        return ERROR_NO_ORDER
    try:
        path = waybill_file_path(ensure_waybill_pdf(order))
    except Exception as error:  # noqa: BLE001 - WeasyPrint/disk problems: counted as a failed attempt
        logger.error("Haridor yuk xati PDF'i tayyorlanmadi (notification %s, %s)", row.pk, type(error).__name__)
        return ERROR_PDF
    api.send_chat_action(chat_id, "upload_document")
    return api.send_document(chat_id, path, row.text or build_waybill_caption(order))


def send_pending_customer_notifications(api, now) -> SendOutcome:
    """Sends at most BATCH_SIZE pending rows, oldest first. Blocked / chat not found: that row fails and the
    customer is marked blocked; offline, Telegram down, 429, wrong token: the row stays pending and the cycle stops."""
    outcome = SendOutcome()
    expire_old(now)
    ids = list(Notification.objects.filter(status=Notification.STATUS_PENDING)
               .order_by("created_at", "id").values_list("pk", flat=True)[:BATCH_SIZE])
    for pk in ids:
        with transaction.atomic():
            row = (Notification.objects.select_for_update(skip_locked=True, of=("self",))
                   .select_related("doc_order__customer").filter(pk=pk, status=Notification.STATUS_PENDING).first())
            if row is None:
                continue  # sent by another process meanwhile, or locked by it right now
            link = core_models.CustomerTelegram.objects.filter(customer_id=row.customer_id).first()
            if link is None:
                _fail(row, ERROR_UNLINKED, outcome)
                continue
            if link.is_blocked:
                _fail(row, ERROR_BLOCKED, outcome)
                continue
            result = _deliver(api, row, link.chat_id)
            if isinstance(result, str):  # no order or no PDF: not Telegram's fault
                row.attempts = min(row.attempts + 1, 32767)
                if result == ERROR_NO_ORDER or row.attempts >= MAX_ATTEMPTS:
                    _fail(row, result, outcome)
                else:
                    row.last_error = result
                    row.save(update_fields=["attempts", "last_error"])
                continue
            if result.ok:
                row.status, row.sent_at, row.last_error = Notification.STATUS_SENT, now, ""
                row.save(update_fields=["status", "sent_at", "last_error"])
                core_models.CustomerTelegram.objects.filter(pk=link.pk).update(
                    last_ok_at=now, last_error="", last_error_at=None)
                outcome.sent += 1
                continue
            row.attempts = min(row.attempts + 1, 32767)
            row.last_error = result.message_uz[:200]
            outcome.errors.append(result.kind)
            if result.kind in PERMANENT_KINDS:
                _fail(row, ERROR_BLOCKED, outcome)
                core_models.CustomerTelegram.objects.filter(pk=link.pk).update(
                    is_blocked=True, last_error=ERROR_BLOCKED, last_error_at=now)
                continue
            if result.kind not in STOP_KINDS and row.attempts >= MAX_ATTEMPTS:
                row.status = Notification.STATUS_FAILED
                outcome.failed += 1
            row.save(update_fields=["status", "attempts", "last_error"])
            if result.kind in STOP_KINDS:
                outcome.stopped_by = result
                break
    return outcome


# ---------- the web "Telegramga yuborish" button ----------

REASON_TEXT_NOT_COMPLETED = "Faqat yakunlangan buyurtmaning yuk xatini yuborish mumkin."
REASON_TEXT_NO_CUSTOMER = "Sotuvda haridor ko'rsatilmagan"
REASON_TEXT_NOT_LINKED = "Haridor hali botga ulanmagan"
REASON_TEXT_BLOCKED = "Haridor botni bloklagan"


def order_telegram_states(order_ids) -> dict:
    """{order_id: {...}} for the send button: is the sale's customer linked / blocked, and the last waybill message
    of that sale. One query whatever the number of orders (the link comes by a join, the last message by
    subqueries)."""
    from django.db.models import OuterRef, Subquery

    import src.documents.models as doc_models

    last = Notification.objects.filter(doc_order_id=OuterRef("pk"), kind=Notification.KIND_WAYBILL).order_by(
        "-created_at", "-id")
    rows = (doc_models.DocOrder.objects.filter(pk__in=list(order_ids))
            .select_related("customer__telegram")
            .annotate(tg_last_status=Subquery(last.values("status")[:1]),
                      tg_last_created=Subquery(last.values("created_at")[:1]),
                      tg_last_sent=Subquery(last.values("sent_at")[:1]),
                      tg_last_error=Subquery(last.values("last_error")[:1]))
            .only("id", "is_completed", "customer__id", "customer__first_name", "customer__last_name",
                  "customer__telegram__id", "customer__telegram__is_blocked"))
    return {order.pk: order_telegram_state(order) for order in rows}


def order_telegram_state(order) -> dict:
    """The state of one order loaded by order_telegram_states() (or any order with .customer loaded)."""
    customer = order.customer if order.customer_id else None
    # a missing reverse one-to-one raises RelatedObjectDoesNotExist, an AttributeError: getattr gives None
    link = getattr(customer, "telegram", None) if customer is not None else None
    if not order.is_completed:
        reason = REASON_TEXT_NOT_COMPLETED
    elif customer is None:
        reason = REASON_TEXT_NO_CUSTOMER
    elif link is None:
        reason = REASON_TEXT_NOT_LINKED
    elif link.is_blocked:
        reason = REASON_TEXT_BLOCKED
    else:
        reason = ""
    state = "nocustomer" if customer is None else ("none" if link is None else ("blocked" if link.is_blocked
                                                                                 else "linked"))
    return {
        "customer_id": customer.pk if customer else None,
        "customer_name": customer.get_full_name if customer else "",
        "customer_linked": link is not None,
        "customer_blocked": bool(link and link.is_blocked),
        "state": state,
        "reason": reason,
        "last_status": getattr(order, "tg_last_status", None),
        "last_at": getattr(order, "tg_last_sent", None) or getattr(order, "tg_last_created", None),
        "last_error": getattr(order, "tg_last_error", None) or "",
    }
