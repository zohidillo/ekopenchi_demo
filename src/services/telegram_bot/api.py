"""Thin Bot API client for the long-polling bot (python manage.py run_telegram_bot).

Every method returns a Result and never raises: the loop decides what to do from `kind`.
Texts come from src/services/telegram.py:KIND_MESSAGES, so the token (it is part of every URL) never reaches
a message, a log line or the database.
"""
import json
import os
from dataclasses import dataclass
from typing import Any, Optional

import requests
from django.conf import settings

from src.services.telegram import (
    CAPTION_MAX_LENGTH, FILE_NOT_FOUND_MESSAGE, KIND_BAD_REQUEST, KIND_MESSAGES, KIND_NETWORK, KIND_NO_TOKEN, KIND_OK,
    KIND_TOO_LARGE, KIND_TOO_MANY, TELEGRAM_API_URL, classify_response, get_telegram_bot_token,
)

CONNECT_TIMEOUT = 5
SEND_TIMEOUT = (CONNECT_TIMEOUT, 20)
DOCUMENT_TIMEOUT = (CONNECT_TIMEOUT, 60)
DOWNLOAD_TIMEOUT = (CONNECT_TIMEOUT, 60)
DOWNLOAD_MAX_BYTES = 20 * 1024 * 1024  # the Bot API's own getFile limit
DOWNLOAD_CHUNK = 64 * 1024
MESSAGE_MAX_LENGTH = 4096


@dataclass(frozen=True)
class Result:
    ok: bool
    kind: str
    message_uz: str = ""
    retry_after: Optional[int] = None
    data: Any = None


def _result(kind, data=None, message=None):
    retry_after = None
    if kind == KIND_TOO_MANY and isinstance(data, dict):
        try:
            retry_after = int((data.get("parameters") or {}).get("retry_after") or 0) or None
        except (TypeError, ValueError):
            retry_after = None
    payload = data.get("result") if isinstance(data, dict) else None
    return Result(kind == KIND_OK, kind, KIND_MESSAGES.get(kind, "") if message is None else message,
                  retry_after, payload)


class TelegramAPI:
    """One requests.Session for the whole process. The token is read from the database by refresh_token(),
    which the runner calls on every loop cycle: a token changed on the settings page works without a restart."""

    def __init__(self, session=None, token_getter=get_telegram_bot_token):
        self.session = session or requests.Session()
        self._token_getter = token_getter
        self.token = None

    def refresh_token(self) -> str:
        self.token = self._token_getter() or ""
        return self.token

    def _call(self, method, payload=None, files=None, timeout=SEND_TIMEOUT) -> Result:
        if getattr(settings, "ERP_DEMO", False):
            return _result(KIND_NO_TOKEN)
        token = self.token if self.token is not None else self.refresh_token()
        if not token:
            return _result(KIND_NO_TOKEN)
        url = f"{TELEGRAM_API_URL}/bot{token}/{method}"
        try:
            if files is not None:
                response = self.session.post(url, data=payload or {}, files=files, timeout=timeout)
            else:
                response = self.session.post(url, json=payload or {}, timeout=timeout)
        except requests.RequestException:
            # the exception text contains the URL with the token: it is dropped here on purpose
            return _result(KIND_NETWORK)
        except Exception:  # noqa: BLE001 - a client must never break the loop (e.g. a broken mock or socket)
            return _result(KIND_NETWORK)
        kind, data = classify_response(response)
        return _result(kind, data)

    def get_updates(self, offset, timeout=25) -> Result:
        payload = {"offset": offset, "timeout": timeout, "allowed_updates": ["message", "callback_query"]}
        return self._call("getUpdates", payload, timeout=(CONNECT_TIMEOUT, timeout + 10))

    def send_message(self, chat_id, text, reply_markup=None) -> Result:
        payload = {"chat_id": chat_id, "text": text[:MESSAGE_MAX_LENGTH], "disable_web_page_preview": True}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self._call("sendMessage", payload)

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None) -> Result:
        payload = {"chat_id": chat_id, "message_id": message_id, "text": text[:MESSAGE_MAX_LENGTH],
                   "disable_web_page_preview": True}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self._call("editMessageText", payload)

    def answer_callback_query(self, callback_query_id, text=None) -> Result:
        payload = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text[:200]
        return self._call("answerCallbackQuery", payload)

    def send_document(self, chat_id, path, caption="") -> Result:
        try:
            with open(path, "rb") as handle:
                files = {"document": (os.path.basename(path), handle, "application/pdf")}
                payload = {"chat_id": chat_id, "caption": (caption or "")[:CAPTION_MAX_LENGTH]}
                return self._call("sendDocument", payload, files=files, timeout=DOCUMENT_TIMEOUT)
        except OSError:
            return _result(KIND_BAD_REQUEST, message=FILE_NOT_FOUND_MESSAGE)

    def send_photo(self, chat_id, png_bytes, caption="", reply_markup=None) -> Result:
        """A PNG made in memory (the site lead's drawing), multipart like send_document; the caller keeps the
        caption within 1024 characters (it is cut here as a last resort). data: the sent message."""
        files = {"photo": ("chizma.png", png_bytes, "image/png")}
        payload = {"chat_id": chat_id, "caption": (caption or "")[:CAPTION_MAX_LENGTH]}
        if reply_markup is not None:
            payload["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
        return self._call("sendPhoto", payload, files=files, timeout=DOCUMENT_TIMEOUT)

    def edit_message_caption(self, chat_id, message_id, caption, reply_markup=None) -> Result:
        payload = {"chat_id": chat_id, "message_id": message_id, "caption": (caption or "")[:CAPTION_MAX_LENGTH]}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self._call("editMessageCaption", payload)

    def get_file(self, file_id) -> Result:
        """data: {"file_path": ..., "file_size": ...} of a photo or document sent to the bot."""
        return self._call("getFile", {"file_id": file_id})

    def download_file(self, file_path, max_bytes=DOWNLOAD_MAX_BYTES) -> Result:
        """data: the file's bytes. Streamed with a size check (Content-Length first, then while reading); a file that
        is larger, cut short or unreachable is a Result with a kind, never an exception. The URL holds the token:
        it is never logged or returned."""
        if getattr(settings, "ERP_DEMO", False):
            return _result(KIND_NO_TOKEN)
        token = self.token if self.token is not None else self.refresh_token()
        if not token:
            return _result(KIND_NO_TOKEN)
        if not isinstance(file_path, str) or not file_path or ".." in file_path:
            return _result(KIND_BAD_REQUEST)
        try:
            with self.session.get(f"{TELEGRAM_API_URL}/file/bot{token}/{file_path}", stream=True,
                                  timeout=DOWNLOAD_TIMEOUT) as response:
                if response.status_code != 200:
                    kind, _data = classify_response(response)
                    return _result(KIND_BAD_REQUEST if kind == KIND_OK else kind)
                expected = response.headers.get("Content-Length")
                if expected and expected.isdigit() and int(expected) > max_bytes:
                    return _result(KIND_TOO_LARGE)
                chunks, size = [], 0
                for chunk in response.iter_content(DOWNLOAD_CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        return _result(KIND_TOO_LARGE)
                    chunks.append(chunk)
                if expected and expected.isdigit() and int(expected) != size:
                    return _result(KIND_NETWORK)  # the connection broke off: never decode half a picture
                return Result(True, KIND_OK, data=b"".join(chunks))
        except requests.RequestException:
            return _result(KIND_NETWORK)  # the exception text contains the URL with the token: dropped
        except Exception:  # noqa: BLE001 - a client must never break the loop
            return _result(KIND_NETWORK)

    def send_chat_action(self, chat_id, action) -> Result:
        return self._call("sendChatAction", {"chat_id": chat_id, "action": action})

    def delete_webhook(self) -> Result:
        return self._call("deleteWebhook", {"drop_pending_updates": False})

    def set_my_commands(self, commands) -> Result:
        return self._call("setMyCommands", {"commands": list(commands)})
