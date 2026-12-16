"""Linking a Telegram chat to a customer (one account <-> one customer). Used by the "Telegram so'rovlar" page and the
customer page; never by the bot itself. Every change runs in one transaction with row locks: the request row (two
staff pressing "Ulash" for the same request wait for each other), the customer row (two chats for one customer)
and the unique chat_id / customer columns as the last guard."""
import hashlib
import re

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Value
from django.db.models.functions import Right
from django.utils.translation import gettext

import src.core.models as core_models
from src.apps.core.api.view.customer import customer_debt_subquery, with_phone_digits
from src.services.customer_debt import customer_total_debt
from src.services.telegram_bot.customer_notify import linked_text

Request = core_models.TelegramLinkRequest
Link = core_models.CustomerTelegram

PENDING_COUNT_CACHE_KEY = "tg_link_requests_pending"
PENDING_COUNT_CACHE_SECONDS = 30
BOT_USERNAME_CACHE_SECONDS = 3600
BOT_USERNAME_MISS_SECONDS = 300
PHONE_TAIL = 9  # an Uzbek number without the country code: "+998 91 168-11-00" and "911681100" match

ERROR_STAFF_CHAT = "Bu Telegram hisob do'kon xodimiga tegishli (Sozlamalar → Telegram). Haridorga ulab bo'lmaydi."
ERROR_CHAT_TAKEN = "Bu Telegram hisob boshqa haridorga ulangan: {name}. Avval o'sha haridor sahifasida uzing."
ERROR_ALREADY_THIS = "Bu Telegram hisob allaqachon shu haridorga ulangan."
ERROR_REPLACE = "Bu haridor boshqa Telegram hisobga ulangan ({old}). Almashtirasizmi?"
ERROR_NO_REQUEST = "So'rov topilmadi yoki allaqachon ko'rib chiqilgan. Sahifani yangilang."
ERROR_NO_PERMISSION = "Haridorni botga faqat administrator ulay oladi."
ERROR_CUSTOMER_LINKED = "Bu Telegram hisob haridorga ulangan."


class LinkError(Exception):
    def __init__(self, message, code="invalid"):
        super().__init__(message)
        self.message = message
        self.code = code


def can_manage_customer_telegram(user) -> bool:
    """Who may link and unlink customers. The one place to widen it later (for example to sellers)."""
    return bool(user and user.is_authenticated and user.is_superuser)


def phone_tail(digits) -> str:
    digits = re.sub(r"\D", "", digits or "")
    return digits[-PHONE_TAIL:] if len(digits) >= 7 else ""


def account_label(tg_name, tg_username, chat_id) -> str:
    parts = [p for p in (tg_name, f"@{tg_username}" if tg_username else "") if p]
    return " ".join(parts) or f"ID {chat_id}"


def _clear_pending_count():
    cache.delete(PENDING_COUNT_CACHE_KEY)


@transaction.atomic
def link_customer(request_or_chat_id, customer, user, *, replace=False) -> Link:
    """Links the chat of a link request (or a bare chat id) to `customer`. Raises LinkError with an Uzbek message;
    code "replace" means the customer has another chat: call again with replace=True after the user confirmed."""
    if not can_manage_customer_telegram(user):
        raise LinkError(gettext(ERROR_NO_PERMISSION), "permission")
    chat_id = getattr(request_or_chat_id, "chat_id", request_or_chat_id)
    request = Request.objects.select_for_update().filter(chat_id=chat_id).first()
    if isinstance(request_or_chat_id, Request) and (request is None or request.status != Request.STATUS_PENDING):
        raise LinkError(gettext(ERROR_NO_REQUEST), "stale")
    customer = core_models.Customer.objects.select_for_update().get(pk=customer.pk)

    if core_models.TelegramRecipient.objects.filter(chat_id=chat_id, is_active=True).exists():
        raise LinkError(gettext(ERROR_STAFF_CHAT), "staff")
    taken = Link.objects.select_for_update().select_related("customer").filter(chat_id=chat_id).first()
    if taken is not None:
        if taken.customer_id == customer.pk:
            raise LinkError(gettext(ERROR_ALREADY_THIS), "same")
        raise LinkError(gettext(ERROR_CHAT_TAKEN).format(name=taken.customer.get_full_name or f"#{taken.customer_id}"), "taken")
    current = Link.objects.select_for_update().filter(customer=customer).first()
    if current is not None:
        if not replace:
            raise LinkError(gettext(ERROR_REPLACE).format(old=account_label(current.tg_name, current.tg_username,
                                                                    current.chat_id)), "replace")
        _drop_link(current)

    try:
        with transaction.atomic():
            link = Link.objects.create(
                customer=customer, chat_id=chat_id, linked_by=user,
                tg_name=request.tg_name if request else "", tg_username=request.tg_username if request else "")
    except IntegrityError:
        raise LinkError(gettext(ERROR_NO_REQUEST), "race")
    if request is not None and request.status != Request.STATUS_LINKED:
        request.status = Request.STATUS_LINKED
        request.save(update_fields=["status", "updated_at"])
    notify_linked(customer, user)
    _clear_pending_count()
    return link


def notify_linked(customer, user):
    """"Siz … sifatida ulandingiz" with the menu, through the queue (the bot sends it within seconds)."""
    from src.services.telegram_bot.customer_notify import enqueue_text

    return enqueue_text(customer, core_models.CustomerNotification.KIND_LINKED,
                        linked_text(customer, customer_total_debt(customer.pk)), user=user)


def _drop_link(link):
    """Removes a link; its chat goes back to the requests list as pending (nothing is sent to it), and the
    customer's messages still waiting for that chat are cancelled."""
    chat_id, customer_id = link.chat_id, link.customer_id
    link.delete()
    Request.objects.filter(chat_id=chat_id).update(status=Request.STATUS_PENDING)
    if not Request.objects.filter(chat_id=chat_id).exists():
        Request.objects.create(chat_id=chat_id, tg_name=link.tg_name, tg_username=link.tg_username)
    core_models.CustomerNotification.objects.filter(
        customer_id=customer_id, status=core_models.CustomerNotification.STATUS_PENDING).update(
        status=core_models.CustomerNotification.STATUS_FAILED, last_error="Haridor botdan uzilgan")


@transaction.atomic
def unlink_customer(customer, user) -> bool:
    if not can_manage_customer_telegram(user):
        raise LinkError(gettext(ERROR_NO_PERMISSION), "permission")
    link = Link.objects.select_for_update().filter(customer=customer).first()
    if link is None:
        return False
    _drop_link(link)
    _clear_pending_count()
    return True


@transaction.atomic
def reject_request(request_id, user):
    if not can_manage_customer_telegram(user):
        raise LinkError(gettext(ERROR_NO_PERMISSION), "permission")
    updated = Request.objects.filter(pk=request_id, status=Request.STATUS_PENDING).update(
        status=Request.STATUS_REJECTED)
    if not updated:
        raise LinkError(gettext(ERROR_NO_REQUEST), "stale")
    _clear_pending_count()


def pending_count() -> int:
    """The sidebar badge: one count query, cached for 30 s (the bot process adds requests; no cross-process
    invalidation is needed for a badge)."""
    count = cache.get(PENDING_COUNT_CACHE_KEY)
    if count is None:
        count = Request.objects.filter(status=Request.STATUS_PENDING).count()
        cache.set(PENDING_COUNT_CACHE_KEY, count, PENDING_COUNT_CACHE_SECONDS)
    return count


def suggestions_for(requests) -> dict:
    """{request.pk: customer (with .debt)} for requests whose *verified* phone matches a customer's phone
    (last 9 digits, however it was typed). Customers already linked are not suggested. One query."""
    tails = {}
    for request in requests:
        tail = phone_tail(request.phone) if request.phone_verified else ""
        if tail:
            tails.setdefault(tail, []).append(request.pk)
    if not tails:
        return {}
    customers = (with_phone_digits(core_models.Customer.objects.filter(telegram__isnull=True))
                 .annotate(phone_tail=Right("phone_digits", Value(PHONE_TAIL)), debt=customer_debt_subquery())
                 .filter(phone_tail__in=list(tails)).order_by("id"))
    result = {}
    for customer in customers:
        for request_id in tails.get(customer.phone_tail, []):
            result.setdefault(request_id, customer)
    return result


def bot_username() -> str:
    """"@shop_bot" from getMe, cached (an hour; a failure for 5 minutes). "" without a token or internet."""
    from src.services.telegram import check_telegram_token, get_telegram_bot_token

    token = get_telegram_bot_token()
    if not token:
        return ""
    key = "tg_bot_username:" + hashlib.sha256(token.encode()).hexdigest()[:16]
    cached = cache.get(key)
    if cached is not None:
        return cached
    ok, text = check_telegram_token(token)
    username = text if ok and text.startswith("@") else ""
    cache.set(key, username, BOT_USERNAME_CACHE_SECONDS if username else BOT_USERNAME_MISS_SECONDS)
    return username
