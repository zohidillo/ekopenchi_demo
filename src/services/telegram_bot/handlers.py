"""Bot handlers: pure functions update(dict) -> list of actions. They read (and, for link requests, write) the
database but never talk to Telegram; the runner (runner.py) executes the actions.

The role comes from the chat id, in this order: an active TelegramRecipient is staff (the staff menu: every
customer); a CustomerTelegram chat is a linked customer (only that customer's own data); anyone else is a guest
(onboarding only, no data at all). Every text is plain (no parse mode), so names with * _ < > are shown as typed.
Personal data is never logged."""
import logging
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Optional

from django.conf import settings
from django.db import transaction
from django.db.models import Case, Count, IntegerField, Value, When
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.core.api.view.customer import customers_with_debt
from src.services.daily_summary import daily_summary, format_daily_report, format_sum
from src.services import site_leads
from src.services.telegram_bot import customer_menu, keyboards, site_lead_notify

logger = logging.getLogger(__name__)

PAGE_SIZE = 10
NAME_MAX = 40
SEARCH_MAX = 100

GREETING = "Assalomu alaykum! Ekopen CRM boti.\nQuyidagi tugmalardan foydalaning."
STALE_BUTTON = "Tugma eskirgan, qaytadan oching."
CUSTOMER_NOT_FOUND = "Haridor topilmadi"
WAYBILL_NOT_FOUND = "Yuk xati topilmadi"
WAYBILL_PREPARING = "Yuk xati tayyorlanmoqda…"
WAYBILL_FAILED = "Yuk xatini tayyorlab bo'lmadi, keyinroq urinib ko'ring."
NO_CUSTOMERS = "Hozircha haridor yo'q."
SEARCH_HINT = "Qidirish uchun ism yoki telefonni yozing."
NOTHING_FOUND = "Hech narsa topilmadi"

GUEST_WELCOME = ("Assalomu alaykum!\n"
                 "Siz hali do'konimiz tizimiga ulanmagansiz.\n"
                 "Telefon raqamingizni pastdagi tugma orqali yuboring — do'kon xodimi sizni tez orada ulaydi.")
GUEST_THANKS = ("Rahmat! So'rovingiz qabul qilindi. "
                "Ulanganingizdan keyin bu yerda qarzingiz va xaridlaringiz ko'rinadi.")
GUEST_WAITING = ("So'rovingiz qabul qilingan. Do'kon xodimi sizni ulashi bilan "
                 "bu yerda qarzingiz va xaridlaringiz ko'rinadi.")
GUEST_REJECTED = "So'rovingiz hali tasdiqlanmagan. Qayta yuborish uchun /start bosing."
GUEST_OWN_CONTACT = "Iltimos, o'z raqamingizni tugma orqali yuboring."

SITE_POSTED = "Saytga joylandi"
SITE_NO_PERMISSION = "Saytga rasm joylash uchun ruxsat yo'q. Admin 'Sozlamalar → Telegram'da yoqishi kerak."
SITE_NO_WORKS = "Saytda hali ish yo'q. Rasm yuboring: birinchi qatori sarlavha bo'ladi."
SITE_SAVE_FAILED = "Rasmni saqlab bo'lmadi"
SITE_DELETED = "Saytdan o'chirildi"
SITE_LIST_SIZE = 5
LEAD_NO_PERMISSION = "Ruxsat yo'q."
LEAD_MARKED = "Belgilandi: {label}"
LEAD_ALREADY = "Holati allaqachon: {label}"
FILE_ID_MAX = 256
UNIQUE_ID_MAX = 64
CAPTION_MAX = 1024

ROLE_STAFF = "staff"
ROLE_CUSTOMER = "customer"
ROLE_GUEST = "guest"


@dataclass(frozen=True)
class SendMessage:
    chat_id: int
    text: str
    reply_markup: Optional[Any] = None


@dataclass(frozen=True)
class EditMessage:
    chat_id: int
    message_id: int
    text: str
    reply_markup: Optional[Any] = None


@dataclass(frozen=True)
class AnswerCallback:
    callback_query_id: str
    text: Optional[str] = None


@dataclass(frozen=True)
class SendDocument:
    """Build (or reuse) the waybill PDF of a completed order and send it to this chat only."""
    chat_id: int
    order_id: int


@dataclass(frozen=True)
class SaveSitePhoto:
    """Download one photo (or image document) sent by a staff member who may post to the site and add it to a work
    (the album's work, or a new one). Done by the runner through src/services/site_works.py."""
    chat_id: int
    message_id: int
    file_id: str
    file_unique_id: str
    caption: str = ""
    media_group_id: Optional[str] = None


@dataclass(frozen=True)
class DeleteSiteWork:
    """"Ha, o'chirish": delete the work and its files, then edit the bot's message (runner)."""
    chat_id: int
    message_id: Optional[int]
    work_id: int


@dataclass(frozen=True)
class EditLead:
    """Edit a lead's message right after a button press: its caption when it is the drawing's photo, else its text.
    reply_markup None removes the buttons."""
    chat_id: int
    message_id: int
    text: str
    reply_markup: Optional[Any] = None
    photo: bool = False


@dataclass(frozen=True)
class SendOnce:
    """A message sent once per key for a short while (one answer for a whole album, not one per photo)."""
    chat_id: int
    text: str
    key: tuple


# ---------- access ----------

def resolve_role(chat_id):
    """("staff", recipient) | ("customer", customer_telegram) | ("guest", None): one query per kind, staff first.
    Called once per update; the result is passed down, so an update never asks twice."""
    recipient = core_models.TelegramRecipient.objects.filter(chat_id=chat_id, is_active=True).first()
    if recipient is not None:
        return ROLE_STAFF, recipient
    link = core_models.CustomerTelegram.objects.select_related("customer").filter(chat_id=chat_id).first()
    if link is not None:
        return ROLE_CUSTOMER, link
    return ROLE_GUEST, None


def _private_chat_id(chat):
    if not isinstance(chat, dict) or chat.get("type") != "private":
        return None
    chat_id = chat.get("id")
    return chat_id if isinstance(chat_id, int) else None


# ---------- texts ----------

def customer_name(customer) -> str:
    name = " ".join(part.strip() for part in (customer.first_name, customer.last_name) if part and part.strip())
    if not name:
        return f"Ismsiz haridor #{customer.pk}"
    return name if len(name) <= NAME_MAX else name[:NAME_MAX - 1] + "…"


def _ordered(qs):
    """Debtors first (largest debt first), then by name and id — a stable order for paging."""
    return qs.order_by(
        Case(When(debt__gt=0, then=Value(0)), default=Value(1), output_field=IntegerField()),
        "-debt", "first_name", "last_name", "id",
    )


def _lines(customers):
    return [f"{index}. {customer_name(c)} — {format_sum(c.debt)} so'm" for index, c in enumerate(customers, start=1)]


def customer_list_view(page):
    """(text, reply_markup, page) of one list page: one count query and one page query."""
    qs = customers_with_debt()
    total = qs.count()
    if not total:
        return NO_CUSTOMERS, None, 1
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(max(page, 1), pages)
    start = (page - 1) * PAGE_SIZE
    customers = list(_ordered(qs).only("id", "first_name", "last_name")[start:start + PAGE_SIZE])
    header = f"👥 Haridorlar — {page}/{pages} sahifa (jami {total})\n{SEARCH_HINT}"
    text = "\n".join([header, ""] + _lines(customers))
    return text, keyboards.customer_list([c.pk for c in customers], page, pages), page


def search_view(query):
    query = query.strip()[:SEARCH_MAX]
    customers = list(_ordered(customers_with_debt(query)).only("id", "first_name", "last_name")[:PAGE_SIZE])
    if not customers:
        return f"🔎 {query}\n{NOTHING_FOUND}.", None
    found = f"birinchi {PAGE_SIZE} tasi" if len(customers) == PAGE_SIZE else f"{len(customers)} ta topildi"
    text = "\n".join([f"🔎 {query} — {found}", ""] + _lines(customers))
    return text, keyboards.customer_list([c.pk for c in customers], 1, None)


def last_orders(customer_id, limit=2):
    return list(
        doc_models.DocOrder.objects.filter(customer_id=customer_id, is_completed=True)
        .order_by("-added_at", "-id")
        .only("id", "waybill_number", "added_at", "total_sum", "paid_amount")[:limit]
    )


def telegram_state_word(customer) -> str:
    # a missing reverse one-to-one raises RelatedObjectDoesNotExist, an AttributeError: getattr gives None
    link = getattr(customer, "telegram", None)
    if link is None:
        return "ulanmagan"
    return "bloklagan" if link.is_blocked else "ulangan"


def customer_card_view(customer, orders):
    phone = (customer.phone_number or "").strip() or "—"
    address = (customer.address or "").strip() or "—"
    lines = [
        f"👤 {customer_name(customer)}",
        f"📞 {phone}",
        f"📍 {address}",
        f"💰 Qarz: {format_sum(customer.debt)} so'm",
        f"📱 Telegram: {telegram_state_word(customer)}",
        "",
        "🧾 So'nggi buyurtmalar:",
    ]
    if not orders:
        lines.append("Buyurtmalar yo'q")
    for index, order in enumerate(orders, start=1):
        total = Decimal(order.total_sum or 0)
        paid = Decimal(order.paid_amount or 0)
        date = timezone.localtime(order.added_at).strftime("%d.%m.%Y") if order.added_at else "—"
        lines.append(
            f"{index}) {order.waybill_number or order.id} · {date} · jami {format_sum(total)} · "
            f"to'langan {format_sum(paid)} · qarz {format_sum(max(total - paid, Decimal('0')))}"
        )
    return "\n".join(lines)


def today_report_text():
    return format_daily_report(daily_summary(timezone.localdate()), so_far=True)


# ---------- dispatch ----------

def handle_update(update) -> list:
    if not isinstance(update, dict):
        return []
    if "message" in update:
        return _handle_message(update["message"])
    if "callback_query" in update:
        return _handle_callback(update["callback_query"])
    return []  # edited messages, channel posts, member updates...


def _command_of(text):
    return text.split()[0].split("@")[0].lower() if text.startswith("/") else None


def _handle_message(message):
    if not isinstance(message, dict):
        return []
    chat_id = _private_chat_id(message.get("chat"))
    if chat_id is None:
        return []
    role, subject = resolve_role(chat_id)
    if role == ROLE_GUEST:
        return _guest_message(chat_id, message)
    if role == ROLE_CUSTOMER:
        return _customer_message(chat_id, subject, message)
    return _staff_message(chat_id, subject, message)


def _short_str(value, limit):
    return value if isinstance(value, str) and 0 < len(value) <= limit else None


def _area(size):
    width, height = size.get("width"), size.get("height")
    return width * height if isinstance(width, int) and isinstance(height, int) else 0


def image_of(message):
    """(file_id, file_unique_id) of the largest photo size, or of a document whose mime type is image/*; else None."""
    photos = message.get("photo")
    photos = [size for size in photos if isinstance(size, dict)] if isinstance(photos, list) else []
    document = message.get("document")
    if photos:
        item = max(photos, key=_area)
    elif isinstance(document, dict) and str(document.get("mime_type") or "").startswith("image/"):
        item = document
    else:
        return None
    file_id = _short_str(item.get("file_id"), FILE_ID_MAX)
    unique_id = _short_str(item.get("file_unique_id"), UNIQUE_ID_MAX)
    return (file_id, unique_id) if file_id and unique_id else None


def _site_photo(chat_id, recipient, message, image):
    media_group_id = _short_str(message.get("media_group_id"), 64)
    if not recipient.can_post_to_site:
        message_id = message.get("message_id")
        return [SendOnce(chat_id, SITE_NO_PERMISSION, ("no_site", chat_id, media_group_id or message_id))]
    caption = message.get("caption") if isinstance(message.get("caption"), str) else ""
    message_id = message.get("message_id") if isinstance(message.get("message_id"), int) else 0
    return [SaveSitePhoto(chat_id, message_id, image[0], image[1], caption[:CAPTION_MAX], media_group_id)]


def _staff_message(chat_id, recipient, message):
    image = image_of(message)
    if image is not None:
        return _site_photo(chat_id, recipient, message, image)
    text = message.get("text")
    if not isinstance(text, str) or not text.strip():
        return []  # stickers, voice...
    text = text.strip()
    command = _command_of(text)
    menu = keyboards.main_menu(recipient.can_post_to_site)

    if command in ("/start", "/menu"):
        return [SendMessage(chat_id, GREETING, menu)]
    if text == keyboards.BUTTON_CUSTOMERS or command == "/haridorlar":
        body, markup, _ = customer_list_view(1)
        return [SendMessage(chat_id, body, markup)]
    if text == keyboards.BUTTON_REPORT or command == "/hisobot":
        return [SendMessage(chat_id, today_report_text(), menu)]
    if recipient.can_post_to_site and (text == keyboards.BUTTON_SITE_WORKS or command == "/ishlar"):
        body, markup = site_list_view()
        return [SendMessage(chat_id, body, markup)]
    if command:
        return [SendMessage(chat_id, GREETING, menu)]
    body, markup = search_view(text)
    return [SendMessage(chat_id, body, markup)]


# ---------- guest: onboarding, no data ----------

def _sender_names(sender):
    sender = sender if isinstance(sender, dict) else {}
    name = " ".join(str(sender.get(key) or "").strip() for key in ("first_name", "last_name")).strip()
    return name[:150], str(sender.get("username") or "").strip()[:64]


def touch_link_request(chat_id, sender, restart=False, phone=None):
    """Creates or refreshes the link request of a guest chat. /start (restart) makes a rejected request pending
    again; any other message keeps a rejected one rejected. A "linked" request whose link is gone (the customer
    was deleted or unlinked) is pending again."""
    Request = core_models.TelegramLinkRequest
    tg_name, tg_username = _sender_names(sender)
    with transaction.atomic():
        request, created = Request.objects.select_for_update().get_or_create(
            chat_id=chat_id, defaults={"tg_name": tg_name, "tg_username": tg_username})
        fields = []
        if not created and (request.tg_name, request.tg_username) != (tg_name, tg_username) and (tg_name or tg_username):
            request.tg_name, request.tg_username = tg_name, tg_username
            fields += ["tg_name", "tg_username"]
        if request.status == Request.STATUS_LINKED or (restart and request.status == Request.STATUS_REJECTED):
            request.status = Request.STATUS_PENDING
            fields.append("status")
        if phone:
            request.phone, request.phone_verified = phone, True
            fields += ["phone", "phone_verified"]
        if fields:
            request.save(update_fields=fields + ["updated_at"])
    return request


def _guest_message(chat_id, message):
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    contact = message.get("contact")
    if isinstance(contact, dict):
        # only the user's own number (Telegram fills user_id for the "share my phone" button)
        if contact.get("user_id") is None or contact.get("user_id") != sender.get("id"):
            return [SendMessage(chat_id, GUEST_OWN_CONTACT, keyboards.contact_request())]
        digits = re.sub(r"\D", "", str(contact.get("phone_number") or ""))[:20]
        if not digits:
            return [SendMessage(chat_id, GUEST_OWN_CONTACT, keyboards.contact_request())]
        touch_link_request(chat_id, sender, phone=digits)
        return [SendMessage(chat_id, GUEST_THANKS, keyboards.REMOVE_KEYBOARD)]

    text = message.get("text") if isinstance(message.get("text"), str) else ""
    command = _command_of(text.strip())
    request = touch_link_request(chat_id, sender, restart=command == "/start")
    if command == "/start" or not request.phone:
        return [SendMessage(chat_id, GUEST_WELCOME, keyboards.contact_request())]
    if request.status == core_models.TelegramLinkRequest.STATUS_REJECTED:
        return [SendMessage(chat_id, GUEST_REJECTED)]
    return [SendMessage(chat_id, GUEST_WAITING)]


# ---------- linked customer: only his own data ----------

def _back_from_block(link):
    """The customer wrote to the bot: he has not blocked it (any more)."""
    if link.is_blocked:
        core_models.CustomerTelegram.objects.filter(pk=link.pk).update(is_blocked=False, last_error="",
                                                                       last_error_at=None)
        link.is_blocked = False


def _customer_message(chat_id, link, message):
    _back_from_block(link)
    customer = link.customer
    text = message.get("text") if isinstance(message.get("text"), str) else ""
    text = text.strip()
    command = _command_of(text)
    if text == keyboards.BUTTON_DEBT or command == "/qarzim":
        body, markup = customer_menu.debt_view(customer)
        return [SendMessage(chat_id, body, markup)]
    if text == keyboards.BUTTON_ORDERS or command == "/xaridlarim":
        body, markup = customer_menu.orders_view(customer)
        return [SendMessage(chat_id, body, markup)]
    if text == keyboards.BUTTON_PAYMENTS or command == "/tolovlarim":
        body, markup = customer_menu.payments_view(customer)
        return [SendMessage(chat_id, body, markup)]
    if command in ("/start", "/menu"):
        return [SendMessage(chat_id, customer_menu.greeting(customer), keyboards.customer_menu())]
    # free text, stickers, a shared contact...: short help and the menu (search stays staff-only)
    return [SendMessage(chat_id, customer_menu.HELP, keyboards.customer_menu())]


def _show(chat_id, message_id, text, markup):
    """Edit the message the button belongs to; send a new one when Telegram did not give it to us."""
    if message_id:
        return EditMessage(chat_id, message_id, text, markup)
    return SendMessage(chat_id, text, markup)


def _handle_callback(query):
    if not isinstance(query, dict):
        return []
    query_id = query.get("id")
    message = query.get("message") if isinstance(query.get("message"), dict) else {}
    chat_id = _private_chat_id(message.get("chat"))
    if chat_id is None or not query_id:
        return []
    message_id = message.get("message_id") if message.get("date") != 0 else None  # date 0: inaccessible message
    role, subject = resolve_role(chat_id)
    if role == ROLE_GUEST:
        return [AnswerCallback(query_id, STALE_BUTTON)]  # an old button of a former link: no data
    if role == ROLE_CUSTOMER:
        return _customer_callback(chat_id, message_id, query_id, subject, query.get("data"))
    data = query.get("data")
    if isinstance(data, str) and data.startswith("sw:"):
        return _site_callback(chat_id, message_id, query_id, subject, data)
    if isinstance(data, str) and data.startswith("sl:"):
        return _lead_callback(chat_id, message_id, query_id, subject, data, bool(message.get("photo")))
    return _staff_callback(chat_id, message_id, query_id, data)


def _staff_callback(chat_id, message_id, query_id, data):
    parsed = keyboards.parse_callback(data)
    if parsed is None:
        return [AnswerCallback(query_id, STALE_BUTTON)]
    kind = parsed[0]
    if kind == "noop":
        return [AnswerCallback(query_id)]
    if kind == "cl":
        text, markup, _ = customer_list_view(parsed[1])
        return [AnswerCallback(query_id), _show(chat_id, message_id, text, markup)]
    if kind == "cs":
        customer_id, page = parsed[1], parsed[2]
        customer = customers_with_debt().filter(pk=customer_id).select_related("telegram").only(
            "id", "first_name", "last_name", "phone_number", "address", "telegram__id", "telegram__is_blocked").first()
        if customer is None:
            text, markup, _ = customer_list_view(page)
            return [AnswerCallback(query_id, CUSTOMER_NOT_FOUND), _show(chat_id, message_id, text, markup)]
        orders = last_orders(customer.pk)
        return [AnswerCallback(query_id),
                _show(chat_id, message_id, customer_card_view(customer, orders), keyboards.customer_card(orders, page))]
    # "wb"
    order_id = parsed[1]
    if not doc_models.DocOrder.objects.filter(pk=order_id, is_completed=True).exists():
        return [AnswerCallback(query_id, WAYBILL_NOT_FOUND)]
    return [AnswerCallback(query_id, WAYBILL_PREPARING), SendDocument(chat_id, order_id)]


def _customer_callback(chat_id, message_id, query_id, link, data):
    _back_from_block(link)
    customer = link.customer
    parsed = keyboards.parse_customer_callback(data)
    if parsed is None:
        return [AnswerCallback(query_id, STALE_BUTTON)]  # a staff button, a crafted or an outdated one
    kind = parsed[0]
    if kind == "noop":
        return [AnswerCallback(query_id)]
    if kind == "wb":
        order_id = parsed[1]
        # ownership on every press: a crafted id of someone else's order sends nothing
        if not doc_models.DocOrder.objects.filter(pk=order_id, customer_id=link.customer_id, is_completed=True).exists():
            return [AnswerCallback(query_id, STALE_BUTTON)]
        return [AnswerCallback(query_id, WAYBILL_PREPARING), SendDocument(chat_id, order_id)]
    if kind == "d":
        text, markup = customer_menu.debt_view(customer)
    elif kind in ("o", "q"):
        text, markup = customer_menu.orders_view(customer, parsed[1], owing_only=kind == "q")
    elif kind == "p":
        text, markup = customer_menu.payments_view(customer, parsed[1])
    else:  # "m"
        text, markup = customer_menu.manual_debts_view(customer, parsed[1])
    return [AnswerCallback(query_id), _show(chat_id, message_id, text, markup)]


# ---------- site works (staff with can_post_to_site) ----------

def site_work_text(work, photo_count):
    """The bot's answer to a posted photo, edited as more album photos arrive and after every button."""
    lines = [f"{SITE_POSTED}: {work.title}", f"Rasmlar: {photo_count}", f"Turi: {work.get_category_display()}"]
    if not work.is_published:
        lines.append("Holati: yashirin (saytda ko'rinmaydi)")
    lines.append(f"{settings.PUBLIC_SITE_URL}{work.get_absolute_url()}")
    return "\n".join(lines)


def site_work_markup(work):
    return keyboards.site_work(work.pk, work.category, work.is_published)


def site_list_view():
    """The last 5 works (any author): one query with the photo counts."""
    works = list(core_models.SiteWork.objects.annotate(photo_count=Count("photos")).order_by(
        "-published_at", "-id")[:SITE_LIST_SIZE])
    if not works:
        return SITE_NO_WORKS, None
    lines = ["🖼 Saytdagi oxirgi ishlar:", ""]
    for index, work in enumerate(works, start=1):
        state = "saytda" if work.is_published else "yashirin"
        lines.append(f"{index}. {work.title} — {work.get_category_display()} · {work.photo_count} ta rasm · {state}")
    lines += ["", "Turini o'zgartirish, yashirish yoki o'chirish uchun raqamni bosing."]
    return "\n".join(lines), keyboards.site_list([work.pk for work in works])


def _site_callback(chat_id, message_id, query_id, recipient, data):
    if not recipient.can_post_to_site:
        return [AnswerCallback(query_id, SITE_NO_PERMISSION)]
    parsed = keyboards.parse_site_callback(data)
    if parsed is None:
        return [AnswerCallback(query_id, STALE_BUTTON)]
    kind, work_id = parsed[0], parsed[1]
    works = core_models.SiteWork.objects.filter(pk=work_id)
    work = works.annotate(photo_count=Count("photos")).first()
    if work is None:
        return [AnswerCallback(query_id, STALE_BUTTON)]
    answer = None
    if kind == "cat":
        work.category = parsed[2]
        works.update(category=work.category, updated_at=timezone.now())
        answer = f"Turi: {work.get_category_display()}"
    elif kind in ("hide", "show"):
        work.is_published = kind == "show"
        works.update(is_published=work.is_published, updated_at=timezone.now())
        answer = "Saytda ko'rinadi" if work.is_published else "Saytdan yashirildi"
    elif kind == "del":
        question = f"\"{work.title}\" saytdan o'chirilsinmi? Rasmlari ham o'chadi."
        return [AnswerCallback(query_id), _show(chat_id, message_id, question, keyboards.site_delete_confirm(work.pk))]
    elif kind == "delok":
        return [AnswerCallback(query_id), DeleteSiteWork(chat_id, message_id, work.pk)]
    # "no", "open" and the changes above: the work's card
    return [AnswerCallback(query_id, answer),
            _show(chat_id, message_id, site_work_text(work, work.photo_count), site_work_markup(work))]


# ---------- site leads (staff with receives_site_leads) ----------

# where each button may move a lead (an old message's button never moves it back)
LEAD_NEXT = {"new": {"contacted", "rejected"}, "contacted": {"agreed", "rejected"}}


def _lead_callback(chat_id, message_id, query_id, recipient, data, photo):
    if not recipient.receives_site_leads:
        return [AnswerCallback(query_id, LEAD_NO_PERMISSION)]
    parsed = keyboards.parse_lead_callback(data)
    if parsed is None:
        return [AnswerCallback(query_id, STALE_BUTTON)]
    action, lead_id = parsed
    lead = core_models.SiteLead.objects.select_related("work").filter(pk=lead_id).first()
    if lead is None:
        return [AnswerCallback(query_id, STALE_BUTTON)]

    def show(text, markup):
        return [EditLead(chat_id, message_id, text, markup, photo)] if message_id else []

    if action == "reject":
        if "rejected" not in LEAD_NEXT.get(lead.status, ()):
            return [AnswerCallback(query_id, LEAD_ALREADY.format(label=lead.get_status_display()))] + show(
                site_lead_notify.lead_text(lead, photo), site_lead_notify.lead_markup(lead))
        question = site_lead_notify.CONFIRM_REJECT.format(id=lead.pk)
        return [AnswerCallback(query_id)] + show(question, keyboards.site_lead_reject_confirm(lead.pk))
    if action == "no":
        answer = None
    elif action in LEAD_NEXT.get(lead.status, ()):
        site_leads.set_status(lead, action, by_name=recipient.name)
        # this message is edited right here; the other recipients' messages by the runner's next pass
        core_models.SiteLeadDelivery.objects.filter(lead=lead, recipient=recipient).update(caption_dirty=False)
        answer = LEAD_MARKED.format(label=lead.get_status_display())
    else:
        answer = LEAD_ALREADY.format(label=lead.get_status_display())
    return [AnswerCallback(query_id, answer)] + show(site_lead_notify.lead_text(lead, photo),
                                                     site_lead_notify.lead_markup(lead))
