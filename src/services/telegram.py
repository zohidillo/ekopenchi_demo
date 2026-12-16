import os
import re
from decimal import Decimal

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

import src.core.models as core_models

# TELEGRAM_API_URL only for tools/ui_check.py --flows (a local stand-in for Telegram); never set on the client
TELEGRAM_API_URL = os.environ.get("TELEGRAM_API_URL", "https://api.telegram.org")
TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")

REACHABLE_CACHE_KEY = "telegram_reachable"
REACHABLE_CACHE_SECONDS = 30
CAPTION_MAX_LENGTH = 1024

INVALID_TOKEN_MESSAGE = "Token noto'g'ri yoki bot o'chirilgan."
NETWORK_ERROR_MESSAGE = "Telegram bilan bog'lanib bo'lmadi. Internetni tekshiring."
NO_TOKEN_MESSAGE = "Bot tokeni kiritilmagan."
BOT_TOKEN_WRONG_MESSAGE = "Bot tokeni noto'g'ri."
BLOCKED_MESSAGE = "Qabul qiluvchi botni bloklagan yoki unga /start yozmagan."
CHAT_NOT_FOUND_MESSAGE = "Bunday Telegram ID topilmadi yoki u botga /start yozmagan."
FILE_TOO_LARGE_MESSAGE = "Fayl juda katta."
TELEGRAM_ERROR_MESSAGE = "Telegram xato qaytardi."
FILE_NOT_FOUND_MESSAGE = "Yuk xati fayli topilmadi."

STATUS_OFFLINE = "Kompyuterda internet yo'q"
STATUS_NO_TOKEN = "Bot tokeni kiritilmagan"
STATUS_NO_RECIPIENTS = "Faol qabul qiluvchi yo'q"


def get_telegram_bot_token() -> str:
    """Single place to read the bot token. Returns "" when not set.
    No caching on purpose: every gunicorn worker must see a token changed on the site at once."""
    if getattr(settings, "ERP_DEMO", False):
        return ""
    return (
        core_models.TelegramSettings.objects.filter(singleton_key=1)
        .values_list("bot_token", flat=True)
        .first()
        or ""
    )


def check_telegram_token(token: str) -> tuple[bool, str]:
    """Calls Telegram getMe. Returns (True, "@username") or (False, <Uzbek message>).
    The token never appears in the returned text (and is not logged)."""
    if getattr(settings, "ERP_DEMO", False):
        return False, NO_TOKEN_MESSAGE
    try:
        response = requests.get(f"{TELEGRAM_API_URL}/bot{token}/getMe", timeout=5)
        data = response.json() if response.content else {}
    except requests.RequestException:
        return False, NETWORK_ERROR_MESSAGE
    except ValueError:
        return False, INVALID_TOKEN_MESSAGE
    if response.status_code != 200 or not data.get("ok"):
        return False, INVALID_TOKEN_MESSAGE
    username = (data.get("result") or {}).get("username") or ""
    return True, f"@{username}" if username else "bot"


def is_telegram_reachable() -> bool:
    """True when api.telegram.org answers (any HTTP status). Cached for 30 seconds so the button
    polling from the browser does not hit the network on every call."""
    if getattr(settings, "ERP_DEMO", False):
        return False
    cached = cache.get(REACHABLE_CACHE_KEY)
    if cached is not None:
        return cached
    try:
        requests.get(TELEGRAM_API_URL, timeout=3)
        reachable = True
    except requests.RequestException:
        reachable = False
    cache.set(REACHABLE_CACHE_KEY, reachable, REACHABLE_CACHE_SECONDS)
    return reachable


def telegram_status() -> dict:
    """What the "Telegramga yuborish" button needs: online, configured, active recipients, first failing reason."""
    online = is_telegram_reachable()
    configured = bool(get_telegram_bot_token())
    recipients = core_models.TelegramRecipient.objects.filter(is_active=True).count()
    if not online:
        reason = STATUS_OFFLINE
    elif not configured:
        reason = STATUS_NO_TOKEN
    elif recipients == 0:
        reason = STATUS_NO_RECIPIENTS
    else:
        reason = ""
    return {"online": online, "configured": configured, "recipients": recipients, "reason": reason}


# Telegram answer kinds shared by the web sends here and the bot (src/services/telegram_bot/api.py)
KIND_OK = "ok"
KIND_BLOCKED = "blocked"
KIND_CHAT_NOT_FOUND = "chat_not_found"
KIND_NOT_MODIFIED = "not_modified"
KIND_QUERY_TOO_OLD = "query_too_old"
KIND_BAD_REQUEST = "bad_request"
KIND_UNAUTHORIZED = "unauthorized"
KIND_CONFLICT = "conflict"
KIND_TOO_MANY = "too_many"
KIND_SERVER = "server"
KIND_NETWORK = "network"
KIND_TOO_LARGE = "too_large"
KIND_NO_TOKEN = "no_token"

# the one table of Uzbek texts per kind; raw Telegram descriptions and URLs (they contain the token) never leave here
KIND_MESSAGES = {
    KIND_OK: "",
    KIND_BLOCKED: BLOCKED_MESSAGE,
    KIND_CHAT_NOT_FOUND: CHAT_NOT_FOUND_MESSAGE,
    KIND_NOT_MODIFIED: "Xabar o'zgarmadi.",
    KIND_QUERY_TOO_OLD: "Tugma eskirgan.",
    KIND_BAD_REQUEST: TELEGRAM_ERROR_MESSAGE,
    KIND_UNAUTHORIZED: BOT_TOKEN_WRONG_MESSAGE,
    KIND_CONFLICT: "Bot boshqa joyda ham ishlayapti (bitta token ikki joyda).",
    KIND_TOO_MANY: "Telegram so'rovlarni vaqtincha chekladi, biroz kutiladi.",
    KIND_SERVER: "Telegram serverida vaqtincha xato.",
    KIND_NETWORK: NETWORK_ERROR_MESSAGE,
    KIND_TOO_LARGE: FILE_TOO_LARGE_MESSAGE,
    KIND_NO_TOKEN: NO_TOKEN_MESSAGE,
}
# the web "Telegramga yuborish" / "Sinov" texts stay exactly as before: other kinds show the general message
_WEB_KINDS = {KIND_OK, KIND_BLOCKED, KIND_CHAT_NOT_FOUND, KIND_UNAUTHORIZED, KIND_TOO_LARGE}


def classify_response(response) -> tuple[str, dict]:
    """HTTP answer of the Bot API -> (kind, parsed JSON or {})."""
    try:
        data = response.json() if response.content else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    status = response.status_code
    if status == 200 and data.get("ok"):
        return KIND_OK, data
    description = str(data.get("description") or "").lower()
    if status in (401, 404):  # 404: Telegram's answer to a malformed token
        return KIND_UNAUTHORIZED, data
    if status == 403:
        return KIND_BLOCKED, data
    if status == 409:
        return KIND_CONFLICT, data
    if status == 413:
        return KIND_TOO_LARGE, data
    if status == 429:
        return KIND_TOO_MANY, data
    if status >= 500:
        return KIND_SERVER, data
    if "chat not found" in description or "peer_id_invalid" in description:
        return KIND_CHAT_NOT_FOUND, data
    if "message is not modified" in description:
        return KIND_NOT_MODIFIED, data
    if "query is too old" in description or "query id is invalid" in description:
        return KIND_QUERY_TOO_OLD, data
    return KIND_BAD_REQUEST, data


def _map_response(response) -> tuple[bool, str]:
    """Telegram answer -> fixed Uzbek text. Raw descriptions (which may contain URLs) are never returned."""
    kind, _ = classify_response(response)
    if kind == KIND_OK:
        return True, ""
    return False, KIND_MESSAGES[kind] if kind in _WEB_KINDS else TELEGRAM_ERROR_MESSAGE


def _post(method: str, data: dict, files=None) -> tuple[bool, str]:
    if getattr(settings, "ERP_DEMO", False):
        return False, NO_TOKEN_MESSAGE
    token = get_telegram_bot_token()
    if not token:
        return False, NO_TOKEN_MESSAGE
    try:
        response = requests.post(f"{TELEGRAM_API_URL}/bot{token}/{method}", data=data, files=files, timeout=(5, 20))
    except (requests.Timeout, requests.ConnectionError):
        cache.delete(REACHABLE_CACHE_KEY)
        return False, NETWORK_ERROR_MESSAGE
    except requests.RequestException:
        return False, TELEGRAM_ERROR_MESSAGE
    return _map_response(response)


def send_text(chat_id: int, text: str) -> tuple[bool, str]:
    return _post("sendMessage", {"chat_id": chat_id, "text": text})


def send_document(chat_id: int, file_path: str, caption: str = "",
                  mime_type: str = "application/pdf") -> tuple[bool, str]:
    try:
        with open(file_path, "rb") as handle:
            files = {"document": (os.path.basename(file_path), handle, mime_type)}
            return _post("sendDocument", {"chat_id": chat_id, "caption": caption[:CAPTION_MAX_LENGTH]}, files=files)
    except OSError:
        return False, FILE_NOT_FOUND_MESSAGE


def format_money(value) -> str:
    """150000 -> "150 000.00" (thousands separated by spaces, two decimals like the site)."""
    return f"{Decimal(value or 0):,.2f}".replace(",", " ")


def build_waybill_caption(order) -> str:
    customer = order.customer.get_full_name if order.customer else "-"
    date = timezone.localtime(order.added_at).strftime("%d.%m.%Y") if order.added_at else ""
    lines = [
        f"Yuk xati {order.waybill_number or order.id}",
        f"Haridor: {customer}",
        f"Sana: {date}",
        f"Jami: {format_money(order.total_sum)} so'm",
        f"To'landi: {format_money(order.paid_amount)} so'm",
        f"Qarz: {format_money(order.remaining_balance)} so'm",
    ]
    return "\n".join(lines)[:CAPTION_MAX_LENGTH]
