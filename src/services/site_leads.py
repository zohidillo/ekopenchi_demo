""""Call me back" leads from the public site: the calculator, the home page's "Aloqa" form and the work pages.

create_lead() is the only way a SiteLead is made. It never trusts the browser: the construction is checked again by
schema.validate and the price is computed again by pricing.estimate (a price sent by the browser is ignored). Spam
is stopped without a captcha:
  - a hidden "website" field (honeypot): when it is filled the answer is a normal "accepted" and nothing is saved;
  - a signed timestamp "t" (TimestampSigner, salt "site-lead") given with the form: sent sooner than 3 s after the
    page was shown -> "fill the form again", older than 6 h or forged -> "the page is old, reload it";
  - the same phone with the same construction (or the same source/work without one) within 30 minutes is a
    duplicate: "accepted" again, nothing new is created;
  - at most 5 leads per IP per hour, 3 per phone per 24 h and 200 for the whole site per 24 h.
The IP itself is never stored, only sha256(SECRET_KEY + ip) for the per-IP limit. Logs carry the lead id only:
never a name, a phone or a comment.

The lead and one SiteLeadDelivery(pending) per active recipient with receives_site_leads are written in one
transaction: the bot sends them later (src/services/telegram_bot/site_lead_notify.py), so a lead is never lost when
the bot is down. Query budget of a calculator lead (test_site_leads_service.py): the duplicate and limit counts in
one aggregate, the estimate (2), the lead, the deliveries (one INSERT ... SELECT)."""
import hashlib
import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

import src.core.models as core_models
from src.core.models.site import PHONE_ERROR, normalize_uz_phone
from src.services.calculator import pricing, schema

logger = logging.getLogger(__name__)

Lead = core_models.SiteLead
Delivery = core_models.SiteLeadDelivery

TOKEN_SALT = "site-lead"
TOKEN_VALUE = "lead"
MIN_FILL_SECONDS = 3
MAX_FORM_AGE = 6 * 60 * 60
DUPLICATE_WINDOW = timedelta(minutes=30)
IP_LIMIT, IP_WINDOW = 5, timedelta(hours=1)
PHONE_LIMIT, PHONE_WINDOW = 3, timedelta(hours=24)
GLOBAL_LIMIT, GLOBAL_WINDOW = 200, timedelta(hours=24)
NAME_MIN, NAME_MAX = 2, 60
COMMENT_MAX = core_models.leads.COMMENT_MAX
TEMPLATE_NAME_MAX = 80
NAME_MARKS = set(" '-`ʻʼ‘’")

NEW_COUNT_CACHE_KEY = "site_leads_new"
NEW_COUNT_CACHE_SECONDS = 30

TOO_FAST = "Iltimos, formani to'ldirib, qaytadan yuboring."
STALE_FORM = "Sahifa eskirgan. Sahifani yangilab, qaytadan yuboring."
NAME_REQUIRED = "Ismingizni yozing."
NAME_LENGTH = "Ism 2–60 harfdan iborat bo'lsin."
NAME_CHARS = "Ismda faqat harflar, bo'sh joy, apostrof (') va chiziqcha (-) bo'lsin."
PHONE_REQUIRED = "Telefon raqamingizni yozing."
COMMENT_LENGTH = "Izoh 500 belgidan oshmasin."
WORK_NOT_FOUND = "Ish topilmadi."
BAD_SOURCE = "Ariza turi noto'g'ri. Sahifani yangilab, qaytadan yuboring."
TOO_MANY = "Juda ko'p ariza. Iltimos, telefon orqali bog'laning: {phone}"

STATUS_BAD_REQUEST = 400
STATUS_TOO_MANY = 429


@dataclass(frozen=True)
class LeadResult:
    ok: bool
    lead: Optional[Lead] = None
    error: str = ""
    field: str = ""
    status: int = 200
    duplicate: bool = False


def _error(message, field="", status=STATUS_BAD_REQUEST):
    return LeadResult(False, None, message, field, status)


# ---------- the form token ----------

def lead_token() -> str:
    """A fresh signed timestamp for the hidden "t" field of every lead form (never cached between visitors)."""
    return signing.TimestampSigner(salt=TOKEN_SALT).sign(TOKEN_VALUE)


def token_error(token) -> str:
    """"" when the form was shown 3 s .. 6 h ago; otherwise the visitor's message."""
    signer = signing.TimestampSigner(salt=TOKEN_SALT)
    try:
        value = signer.unsign(str(token or ""), max_age=MAX_FORM_AGE)
        shown_at = signing.b62_decode(str(token).rsplit(signer.sep, 2)[1])  # "value:timestamp:signature"
    except (signing.BadSignature, ValueError, IndexError):  # SignatureExpired is a BadSignature
        return STALE_FORM
    if value != TOKEN_VALUE:
        return STALE_FORM
    if timezone.now().timestamp() - shown_at < MIN_FILL_SECONDS:
        return TOO_FAST
    return ""


# ---------- fields ----------

def clean_name(value):
    """(name, error): spaces collapsed; 2-60 characters of letters, spaces, apostrophes and hyphens."""
    name = " ".join(str(value or "").split())
    if not name:
        return "", NAME_REQUIRED
    if not NAME_MIN <= len(name) <= NAME_MAX:
        return "", NAME_LENGTH
    if any(not (ch.isalpha() or ch in NAME_MARKS) for ch in name) or sum(ch.isalpha() for ch in name) < NAME_MIN:
        return "", NAME_CHARS
    return name, ""


def clean_phone(value):
    phone = normalize_uz_phone(str(value or ""))
    if phone == "":
        return "", PHONE_REQUIRED
    if phone is None:
        return "", PHONE_ERROR
    return phone, ""


def clean_comment(value):
    """Control characters removed (line breaks kept), stripped, at most 500 characters."""
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch == "\n" or unicodedata.category(ch)[0] != "C").strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) > COMMENT_MAX:
        return "", COMMENT_LENGTH
    return text, ""


def construction_hash(data) -> str:
    """SHA-256 of the canonical JSON (sorted keys, no spaces): the same drawing gives the same hash."""
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def ip_hash(ip) -> str:
    return hashlib.sha256(f"{settings.SECRET_KEY}{ip or ''}".encode("utf-8")).hexdigest()


def request_meta(request) -> dict:
    """What create_lead needs from the request: the client IP (only hashed) and the user agent."""
    from src.core.client_ip import client_ip

    return {"ip": client_ip(request) or "", "user_agent": request.META.get("HTTP_USER_AGENT", "")}


# ---------- limits ----------

def _limits(phone, source, digest, work_id, ip_digest, now):
    """One aggregate: the duplicate's id and the three limit counts."""
    if digest:
        same = Q(construction_hash=digest)
    else:
        same = Q(source=source, construction_hash="", work_id=work_id)
    duplicate = Q(phone=phone, added_at__gte=now - DUPLICATE_WINDOW) & same
    since = now - max(IP_WINDOW, PHONE_WINDOW, GLOBAL_WINDOW)
    return Lead.objects.filter(added_at__gte=since).aggregate(
        duplicate_id=Max("pk", filter=duplicate),
        by_ip=Count("pk", filter=Q(ip_hash=ip_digest, added_at__gte=now - IP_WINDOW)),
        by_phone=Count("pk", filter=Q(phone=phone, added_at__gte=now - PHONE_WINDOW)),
        total=Count("pk", filter=Q(added_at__gte=now - GLOBAL_WINDOW)),
    )


def _too_many(site):
    phones = site.calc_phones if site.calc_phones else site.phones
    from src.core.templatetags.site_tags import uz_phone

    return _error(TOO_MANY.format(phone=uz_phone(phones[0]) if phones else "").strip(), status=STATUS_TOO_MANY)


def _add_deliveries(lead_id, now):
    """One pending delivery per active recipient with receives_site_leads, in a single INSERT ... SELECT."""
    delivery, recipient = Delivery._meta.db_table, core_models.TelegramRecipient._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {delivery} (lead_id, recipient_id, status, attempts, next_attempt_at, last_error, "
            f"caption_dirty, added_at, updated_at) "
            f"SELECT %s, id, %s, 0, %s, '', false, %s, %s FROM {recipient} "
            f"WHERE is_active AND receives_site_leads",
            [lead_id, Delivery.STATUS_PENDING, now, now, now])


def clear_new_count():
    cache.delete(NEW_COUNT_CACHE_KEY)


def new_count() -> int:
    """The sidebar badge: one count query, cached for 30 s; create_lead and set_status clear it."""
    count = cache.get(NEW_COUNT_CACHE_KEY)
    if count is None:
        count = Lead.objects.filter(status=Lead.Status.NEW).count()
        cache.set(NEW_COUNT_CACHE_KEY, count, NEW_COUNT_CACHE_SECONDS)
    return count


# ---------- create ----------

def create_lead(*, source, data, request_meta, site=None) -> LeadResult:
    """Checks the visitor's form (data: a dict of the JSON body or the POST) and saves the lead with its
    deliveries. ok=True with lead=None: the honeypot (nothing saved); duplicate=True: an existing lead."""
    if str(data.get("website") or "").strip():
        logger.info("Site lead: honeypot")
        return LeadResult(True)
    error = token_error(data.get("t"))
    if error:
        return _error(error, "t")
    if source not in Lead.Source.values:
        return _error(BAD_SOURCE)
    name, error = clean_name(data.get("name"))
    if error:
        return _error(error, "name")
    phone, error = clean_phone(data.get("phone"))
    if error:
        return _error(error, "phone")
    comment, error = clean_comment(data.get("comment"))
    if error:
        return _error(error, "comment")

    site = site or core_models.SiteSettings.get_solo()
    construction, stored, digest, template_name, work = None, None, "", "", None
    if source == Lead.Source.CALCULATOR:
        try:
            construction = schema.validate(data.get("construction"), site)
        except schema.ConstructionError as failure:
            return _error(failure.message, "construction")
        stored = schema.to_data(construction)
        digest = construction_hash(stored)
        template_name = " ".join(str(data.get("template_name") or "").split())[:TEMPLATE_NAME_MAX]
    elif source == Lead.Source.WORK:
        work_id = data.get("work_id")
        work_id = int(work_id) if str(work_id or "").isdigit() and len(str(work_id)) <= 12 else None
        work = (core_models.SiteWork.objects.filter(pk=work_id, is_published=True).only("id", "title").first()
                if work_id else None)
        if work is None:
            return _error(WORK_NOT_FOUND, "work_id")

    now = timezone.now()
    ip_digest = ip_hash(request_meta.get("ip"))
    counts = _limits(phone, source, digest, work.pk if work else None, ip_digest, now)
    if counts["duplicate_id"]:
        return LeadResult(True, Lead(pk=counts["duplicate_id"]), duplicate=True)
    if (counts["by_ip"] >= IP_LIMIT or counts["by_phone"] >= PHONE_LIMIT or counts["total"] >= GLOBAL_LIMIT):
        logger.info("Site lead: limit reached")
        return _too_many(site)

    price = None
    if construction is not None:
        result = pricing.estimate(construction, site=site)
        price = result.price if result.ok else None

    with transaction.atomic():
        lead = Lead.objects.create(
            source=source, work=work, name=name, phone=phone, comment=comment, construction=stored,
            construction_hash=digest, template_name=template_name, estimate_price=price, ip_hash=ip_digest,
            user_agent=str(request_meta.get("user_agent") or "")[:200])
        _add_deliveries(lead.pk, now)
        transaction.on_commit(clear_new_count)
    logger.info("Site lead %s created", lead.pk)
    return LeadResult(True, lead)


# ---------- status ----------

def set_status(lead, status, *, by_name) -> bool:
    """New status (with who and when); the sent bot messages are marked for an edit so every recipient sees it.
    The same status again changes nothing and returns False."""
    if status not in Lead.Status.values or lead.status == status:
        return False
    with transaction.atomic():
        lead.set_status_fields(status, by_name)
        lead.save(update_fields=["status", "status_changed_at", "status_changed_by", "updated_at"])
        Delivery.objects.filter(lead=lead, status=Delivery.STATUS_SENT).update(caption_dirty=True)
        transaction.on_commit(clear_new_count)
    logger.info("Site lead %s: status %s", lead.pk, status)
    return True
