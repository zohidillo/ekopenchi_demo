"""The long-polling loop of the bot (python manage.py run_telegram_bot; docker service "bot").
Never run from gunicorn. It never exits on an error: offline, Telegram down, a wrong token, Postgres restarting or a
broken update only make it wait and try again. SIGTERM / Ctrl+C stop it cleanly."""
import logging
import signal
import time as time_module

from django.db import InterfaceError, OperationalError, close_old_connections, connection
from django.utils import timezone

import src.core.models as core_models
from src.services.telegram import (
    KIND_CONFLICT, KIND_NETWORK, KIND_NO_TOKEN, KIND_NOT_MODIFIED, KIND_QUERY_TOO_OLD, KIND_SERVER, KIND_TOO_MANY,
    KIND_UNAUTHORIZED, build_waybill_caption,
)
from src.services import site_works
from src.services.telegram_bot import customer_notify, daily_report, handlers, keyboards, site_lead_notify
from src.services.telegram_bot.api import TelegramAPI
from src.services.waybill import ensure_waybill_pdf, waybill_file_path

logger = logging.getLogger(__name__)

ADVISORY_LOCK_KEY = 7_340_551_001  # any constant; the same for every bot process on this database
POLL_TIMEOUT = 25
POLL_TIMEOUT_QUEUE = 5  # customer messages are waiting: come back soon instead of holding getUpdates for 25 s
REPORT_EVERY = 60
HEARTBEAT_EVERY = 30
NO_TOKEN_SLEEP = 30
NO_TOKEN_LOG_EVERY = 300
UNAUTHORIZED_SLEEP = 300
CONFLICT_SLEEP = 60
DB_DOWN_SLEEP = 10
BACKOFF_START = 5
BACKOFF_MAX = 120
WAYBILL_REPEAT_SECONDS = 10
SEND_ONCE_SECONDS = 120  # one "no permission" answer for a whole album
LOCK_BUSY_SLEEP = 60

ERROR_NO_TOKEN = "Bot tokeni kiritilmagan"
ERROR_BAD_TOKEN = "Bot tokeni noto'g'ri"
ERROR_CONFLICT = "Bot boshqa joyda ham ishlayapti (bitta token ikki joyda)"
ERROR_OFFLINE = "Internet yo'q yoki Telegram javob bermayapti"
ERROR_TOO_MANY = "Telegram so'rovlarni vaqtincha chekladi"


class BotRunner:
    def __init__(self, api=None, sleep=time_module.sleep, clock=time_module.monotonic, now=timezone.now, lock=None):
        self.api = api or TelegramAPI()
        self.lock = lock
        self.sleep = sleep
        self.clock = clock
        self.now = now
        self.started_token = None  # the token delete_webhook/set_my_commands were done for
        self.backoff = 0
        self.last_report_at = None
        self.last_heartbeat_at = None
        self.last_no_token_log = None
        self.recent_waybills = {}
        self.sent_once = {}
        self.notify_paused_until = None  # after a 429 on a customer message: Telegram's retry_after
        self.leads_paused_until = None  # the same for the site leads
        self.stopping = False

    # ---------- state ----------
    def set_error(self, text):
        core_models.TelegramBotState.load()
        core_models.TelegramBotState.objects.filter(singleton_key=1).update(
            last_error=text[:200], last_error_at=self.now())

    def clear_error(self):
        core_models.TelegramBotState.objects.filter(singleton_key=1).exclude(last_error="").update(
            last_error="", last_error_at=None)

    def heartbeat(self, force=False):
        moment = self.clock()
        if not force and self.last_heartbeat_at is not None and moment - self.last_heartbeat_at < HEARTBEAT_EVERY:
            return
        core_models.TelegramBotState.load()
        core_models.TelegramBotState.objects.filter(singleton_key=1).update(last_seen_at=self.now())
        self.last_heartbeat_at = moment

    # ---------- one iteration ----------
    def run_once(self):
        """One poll + (every 60 s) the daily report + pending customer messages. Returns the number of seconds the
        caller should wait."""
        close_old_connections()
        try:
            return self._iteration()
        except (OperationalError, InterfaceError):
            logger.warning("Telegram bot: database unavailable, retrying in %s s", DB_DOWN_SLEEP)
            close_old_connections()
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass
            return DB_DOWN_SLEEP

    def _iteration(self):
        state = core_models.TelegramBotState.load()
        token = self.api.refresh_token()
        self.heartbeat()
        if not token:
            moment = self.clock()
            if self.last_no_token_log is None or moment - self.last_no_token_log >= NO_TOKEN_LOG_EVERY:
                self.set_error(ERROR_NO_TOKEN)
                self.last_no_token_log = moment
            self.started_token = None
            return NO_TOKEN_SLEEP
        self.last_no_token_log = None

        if self.started_token != token:
            result = self.api.delete_webhook()
            if not result.ok:
                return self.failure_wait(result)
            self.api.set_my_commands(keyboards.BOT_COMMANDS)
            self.started_token = token

        self.daily_reports()
        self.customer_notifications()
        self.site_leads()

        timeout = POLL_TIMEOUT_QUEUE if customer_notify.has_pending() else POLL_TIMEOUT
        result = self.api.get_updates(offset=state.last_update_id + 1, timeout=timeout)
        if not result.ok:
            return self.failure_wait(result)
        self.backoff = 0
        self.clear_error()
        for update in result.data or []:
            self.process(update)
        return 0

    def failure_wait(self, result):
        kind = result.kind
        if kind == KIND_UNAUTHORIZED:
            self.set_error(ERROR_BAD_TOKEN)
            self.started_token = None
            return UNAUTHORIZED_SLEEP
        if kind == KIND_CONFLICT:
            self.set_error(ERROR_CONFLICT)
            self.started_token = None  # delete_webhook again next time (a webhook also answers 409)
            return CONFLICT_SLEEP
        if kind == KIND_TOO_MANY:
            self.set_error(ERROR_TOO_MANY)
            return result.retry_after or BACKOFF_START
        if kind == KIND_NO_TOKEN:
            return NO_TOKEN_SLEEP
        # network, server and anything unexpected: 5, 10, 20 ... 120 s
        self.backoff = BACKOFF_START if not self.backoff else min(self.backoff * 2, BACKOFF_MAX)
        if kind in (KIND_NETWORK, KIND_SERVER):
            self.set_error(ERROR_OFFLINE)
        return self.backoff

    # ---------- updates ----------
    def process(self, update):
        update_id = update.get("update_id") if isinstance(update, dict) else None
        try:
            for action in handlers.handle_update(update):
                self.execute(action)
        except (OperationalError, InterfaceError):
            raise  # the database is down: do not skip the update, it is read again after reconnecting
        except Exception as error:  # noqa: BLE001 - one broken update must not stop the bot
            logger.error("Telegram bot: update %s failed (%s)", update_id, type(error).__name__)
        if isinstance(update_id, int):
            core_models.TelegramBotState.objects.filter(singleton_key=1, last_update_id__lt=update_id).update(
                last_update_id=update_id)

    def execute(self, action):
        if isinstance(action, handlers.SendMessage):
            self.api.send_message(action.chat_id, action.text, action.reply_markup)
        elif isinstance(action, handlers.EditMessage):
            result = self.api.edit_message_text(action.chat_id, action.message_id, action.text, action.reply_markup)
            if not result.ok and result.kind != KIND_NOT_MODIFIED:
                # the old message cannot be edited (too old, deleted): show the same content as a new message
                self.api.send_message(action.chat_id, action.text, action.reply_markup)
        elif isinstance(action, handlers.AnswerCallback):
            result = self.api.answer_callback_query(action.callback_query_id, action.text)
            if not result.ok and result.kind != KIND_QUERY_TOO_OLD:
                logger.info("Telegram bot: callback answer failed (%s)", result.kind)
        elif isinstance(action, handlers.SendDocument):
            self.send_waybill(action.chat_id, action.order_id)
        elif isinstance(action, handlers.SaveSitePhoto):
            self.save_site_photo(action)
        elif isinstance(action, handlers.DeleteSiteWork):
            self.delete_site_work(action)
        elif isinstance(action, handlers.EditLead):
            if action.photo:
                result = self.api.edit_message_caption(action.chat_id, action.message_id, action.text,
                                                       action.reply_markup)
            else:
                result = self.api.edit_message_text(action.chat_id, action.message_id, action.text, action.reply_markup)
            if not result.ok and result.kind != KIND_NOT_MODIFIED:
                logger.info("Telegram bot: lead message not edited (%s)", result.kind)
        elif isinstance(action, handlers.SendOnce):
            moment = self.clock()
            self.sent_once = {k: t for k, t in self.sent_once.items() if moment - t < SEND_ONCE_SECONDS}
            if action.key not in self.sent_once:
                self.sent_once[action.key] = moment
                self.api.send_message(action.chat_id, action.text)

    def send_waybill(self, chat_id, order_id):
        import src.documents.models as doc_models

        moment = self.clock()
        key = (chat_id, order_id)
        if moment - self.recent_waybills.get(key, float("-inf")) < WAYBILL_REPEAT_SECONDS:
            return  # the same button pressed again within 10 s
        self.recent_waybills = {k: t for k, t in self.recent_waybills.items() if moment - t < WAYBILL_REPEAT_SECONDS}
        self.recent_waybills[key] = moment

        order = doc_models.DocOrder.objects.select_related("customer").filter(pk=order_id, is_completed=True).first()
        if order is None:
            self.api.send_message(chat_id, handlers.WAYBILL_NOT_FOUND)
            return
        self.api.send_chat_action(chat_id, "upload_document")
        try:
            path = waybill_file_path(ensure_waybill_pdf(order))
        except (OperationalError, InterfaceError):
            raise
        except Exception as error:  # noqa: BLE001 - WeasyPrint/disk problems must not reach the chat as a traceback
            logger.error("Telegram bot: waybill PDF of order %s failed (%s)", order_id, type(error).__name__)
            self.api.send_message(chat_id, handlers.WAYBILL_FAILED)
            return
        result = self.api.send_document(chat_id, path, build_waybill_caption(order))
        if not result.ok:
            self.api.send_message(chat_id, result.message_uz or handlers.WAYBILL_FAILED)

    # ---------- site works ----------
    def save_site_photo(self, action):
        """One photo at a time, inside the polling loop (a 12 MP photo takes about a second). The first photo of a
        work gets "Saytga joylandi" with the buttons; later photos of the same album edit that message."""
        self.api.send_chat_action(action.chat_id, "upload_photo")
        try:
            result = site_works.save_from_telegram(action, self.api)
        except (OperationalError, InterfaceError):
            raise
        except Exception as error:  # noqa: BLE001 - one photo must never stop the polling
            logger.error("Telegram bot: site photo failed (%s)", type(error).__name__)
            self.api.send_message(action.chat_id, f"{handlers.SITE_SAVE_FAILED}. Qaytadan yuboring.")
            return
        if result.error:
            self.api.send_message(action.chat_id, f"{handlers.SITE_SAVE_FAILED}: {result.error}")
        work = result.work
        if work is None:
            return
        text, markup = handlers.site_work_text(work, result.photo_count), handlers.site_work_markup(work)
        if work.bot_reply_message_id:
            reply = self.api.edit_message_text(action.chat_id, work.bot_reply_message_id, text, markup)
            if reply.ok or reply.kind == KIND_NOT_MODIFIED:
                return
        reply = self.api.send_message(action.chat_id, text, markup)
        message_id = (reply.data or {}).get("message_id") if reply.ok and isinstance(reply.data, dict) else None
        if isinstance(message_id, int):
            core_models.SiteWork.objects.filter(pk=work.pk).update(bot_reply_message_id=message_id)

    def delete_site_work(self, action):
        title = site_works.delete_work(action.work_id)
        text = f"{handlers.SITE_DELETED}: {title}" if title is not None else handlers.STALE_BUTTON
        if action.message_id:
            result = self.api.edit_message_text(action.chat_id, action.message_id, text)
            if result.ok or result.kind == KIND_NOT_MODIFIED:
                return
        self.api.send_message(action.chat_id, text)

    # ---------- daily report ----------
    def daily_reports(self, force=False):
        moment = self.clock()
        if not force and self.last_report_at is not None and moment - self.last_report_at < REPORT_EVERY:
            return None
        self.last_report_at = moment
        now = self.now()
        daily_report.ensure_deliveries(now)
        outcome = daily_report.send_pending(self.api, now)
        if outcome.stopped_by is not None and outcome.stopped_by.kind == KIND_TOO_MANY:
            # respect retry_after before the next report cycle
            self.last_report_at = moment + (outcome.stopped_by.retry_after or 0)
        return outcome

    # ---------- customer messages (waybills, debt changes) ----------
    def customer_notifications(self):
        moment = self.clock()
        if self.notify_paused_until is not None and moment < self.notify_paused_until:
            return None
        self.notify_paused_until = None
        try:
            outcome = customer_notify.send_pending_customer_notifications(self.api, self.now())
        except (OperationalError, InterfaceError):
            raise  # the database is down: run_once() waits and reconnects
        except Exception as error:  # noqa: BLE001 - customer messages must never stop the staff bot's polling
            logger.error("Telegram bot: customer notifications failed (%s)", type(error).__name__)
            return None
        if outcome.stopped_by is not None and outcome.stopped_by.kind == KIND_TOO_MANY:
            self.notify_paused_until = moment + (outcome.stopped_by.retry_after or BACKOFF_START)
        return outcome

    # ---------- site leads (src/services/site_leads.py writes them, this sends and edits them) ----------
    def site_leads(self):
        moment = self.clock()
        if self.leads_paused_until is not None and moment < self.leads_paused_until:
            return None
        self.leads_paused_until = None
        try:
            outcome = site_lead_notify.send_pending_site_leads(self.api, self.now())
        except (OperationalError, InterfaceError):
            raise  # the database is down: run_once() waits and reconnects
        except Exception as error:  # noqa: BLE001 - leads must never stop the staff bot's polling
            logger.error("Telegram bot: site leads failed (%s)", type(error).__name__)
            return None
        if outcome.stopped_by is not None and outcome.stopped_by.kind == KIND_TOO_MANY:
            self.leads_paused_until = moment + (outcome.stopped_by.retry_after or BACKOFF_START)
        return outcome

    # ---------- main loop ----------
    def request_stop(self, *_):
        self.stopping = True

    def run_forever(self):
        signal.signal(signal.SIGTERM, self.request_stop)
        signal.signal(signal.SIGINT, self.request_stop)
        logger.warning("Telegram bot started")
        try:
            while not self.stopping:
                if self.lock is not None and not self.lock.held():
                    logger.error("Telegram bot: another bot process took the lock, stopping")
                    break
                try:
                    wait = self.run_once()
                except Exception as error:  # noqa: BLE001 - the loop itself never dies
                    logger.error("Telegram bot: loop error (%s)", type(error).__name__)
                    wait = BACKOFF_START
                self.pause(wait)
        finally:
            logger.warning("Telegram bot stopped")

    def pause(self, seconds):
        """Sleep in 1-second steps so SIGTERM (docker stop) ends the process quickly."""
        end = self.clock() + seconds
        while not self.stopping and self.clock() < end:
            self.sleep(min(1, max(end - self.clock(), 0)))


class SingleInstanceLock:
    """PostgreSQL advisory lock on a connection of its own (not touched by close_old_connections): while it is
    held no second bot process on the same database can run. If Postgres restarted, the lock is taken again; if
    someone else took it meanwhile, held() is False and the runner stops."""

    def __init__(self, key=ADVISORY_LOCK_KEY):
        self.key = key
        self.conn = None

    def _try_lock(self):
        from django.db import connections

        if self.conn is None:
            self.conn = connections.create_connection("default")
        with self.conn.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [self.key])
            return bool(cursor.fetchone()[0])

    def acquire(self) -> bool:
        try:
            return self._try_lock()
        except (OperationalError, InterfaceError):
            self.close()
            raise

    def held(self) -> bool:
        """True while our lock connection is alive (or the lock was taken again after a database restart)."""
        try:
            with self.conn.cursor() as cursor:
                cursor.execute("SELECT 1")
            return True
        except (OperationalError, InterfaceError):
            self.close()
            try:
                return self._try_lock()
            except (OperationalError, InterfaceError):
                self.close()
                return True  # the database is still down: nobody else can run either; try again later

    def close(self):
        """Releases the lock explicitly, then closes the connection. Closing alone frees it only when the server
        has finished ending that session, which is not immediate: another process could still see it taken."""
        if self.conn is not None:
            try:
                with self.conn.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [self.key])
            except Exception:  # noqa: BLE001 - a dead connection holds no lock any more
                pass
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001
                pass
            self.conn = None
