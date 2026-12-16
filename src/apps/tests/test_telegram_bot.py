"""Telegram bot: handlers (pure), runner and the failure modes of docs/OZGARISHLAR.md "Telegram bot" (Phase 7)."""
import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import OperationalError
from django.test import TestCase
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase
from src.services.telegram_bot import handlers as h
from src.services.telegram_bot import keyboards
from src.services.telegram_bot.api import Result

CHAT = 5001
STRANGER = 9009


def message(text, chat_id=CHAT, chat_type="private"):
    return {"update_id": 1, "message": {"message_id": 10, "date": 1, "text": text,
                                        "chat": {"id": chat_id, "type": chat_type}}}


def callback(data, chat_id=CHAT, message_id=77, query_id="q1"):
    return {"update_id": 2, "callback_query": {
        "id": query_id, "data": data, "from": {"id": chat_id},
        "message": {"message_id": message_id, "date": 1, "chat": {"id": chat_id, "type": "private"}}}}


def buttons(markup):
    return [b for row in (markup or {}).get("inline_keyboard", []) for b in row]


class BotHandlerTests(WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        self.recipient = core_models.TelegramRecipient.objects.create(name="Ega", chat_id=CHAT)

    def make_customers(self, count, **fields):
        return core_models.Customer.objects.bulk_create(
            [core_models.Customer(first_name=f"Mijoz{i:03d}", **fields) for i in range(count)])

    # ---- access ----
    def test_stranger_gets_onboarding_and_no_data(self):
        # since the customer bot a stranger is a guest: the onboarding text with the phone button, never data
        for update in (message("👥 Haridorlar", chat_id=STRANGER), message("/start", chat_id=STRANGER)):
            (action,) = h.handle_update(update)
            self.assertEqual(action.text, h.GUEST_WELCOME)
            self.assertTrue(action.reply_markup["keyboard"][0][0]["request_contact"])

        actions = h.handle_update(callback("v1:cl:1", chat_id=STRANGER))
        self.assertEqual(actions, [h.AnswerCallback("q1", h.STALE_BUTTON)])

    def test_inactive_recipient_is_a_stranger(self):
        self.recipient.is_active = False
        self.recipient.save()
        self.assertEqual([a.text for a in h.handle_update(message("👥 Haridorlar"))], [h.GUEST_WELCOME])

    def test_groups_channels_edits_stickers_are_ignored(self):
        self.assertEqual(h.handle_update(message("👥 Haridorlar", chat_type="group")), [])
        self.assertEqual(h.handle_update({"update_id": 3, "edited_message": {"text": "x"}}), [])
        self.assertEqual(h.handle_update({"update_id": 4, "channel_post": {"text": "x"}}), [])
        sticker = message("x")
        del sticker["message"]["text"]
        sticker["message"]["sticker"] = {"file_id": "a"}
        self.assertEqual(h.handle_update(sticker), [])
        self.assertEqual(h.handle_update("garbage"), [])

    # ---- menu ----
    def test_start_shows_reply_keyboard(self):
        (action,) = h.handle_update(message("/start"))
        self.assertEqual(action.text, h.GREETING)
        self.assertEqual(action.reply_markup["keyboard"], [[{"text": "👥 Haridorlar"}, {"text": "📊 Bugungi hisobot"}]])
        self.assertTrue(action.reply_markup["resize_keyboard"])
        self.assertTrue(action.reply_markup["is_persistent"])
        self.assertEqual(h.handle_update(message("/menu@EkopenBot"))[0].text, h.GREETING)

    # ---- list ----
    def test_customer_list_first_page_ten_rows_and_number_buttons(self):
        self.make_customers(23)
        total = core_models.Customer.objects.count()
        with self.assertNumQueries(3):  # access check + count + page
            (action,) = h.handle_update(message("👥 Haridorlar"))
        pages = (total + 9) // 10
        self.assertIn(f"👥 Haridorlar — 1/{pages} sahifa (jami {total})", action.text)
        self.assertIn(h.SEARCH_HINT, action.text)
        rows = [line for line in action.text.splitlines() if re.match(r"^\d+\. ", line)]
        self.assertEqual(len(rows), 10)
        self.assertTrue(rows[0].startswith("1. ") and rows[-1].startswith("10. "))
        keyboard = action.reply_markup["inline_keyboard"]
        self.assertEqual([len(r) for r in keyboard[:2]], [5, 5])
        self.assertEqual([b["text"] for b in keyboard[2]], [f"1/{pages}", "▶️"])
        for b in buttons(action.reply_markup):
            self.assertLessEqual(len(b["callback_data"].encode()), 64)

    def test_debtors_first_by_debt_descending(self):
        small, big = self.make_customers(2)
        core_models.CustomerDebt.objects.create(customer=small, total_debt=Decimal("100"))
        core_models.CustomerDebt.objects.create(customer=big, total_debt=Decimal("1250000"))
        text = h.customer_list_view(1)[0]
        lines = text.splitlines()
        self.assertEqual(lines[3], f"1. {big.first_name} — 1 250 000 so'm")
        self.assertTrue(lines[4].startswith("2. "))
        self.assertIn("0 so'm", text)

    def test_paging_edits_same_message_and_numbers_restart(self):
        self.make_customers(15)
        actions = h.handle_update(callback("v1:cl:2"))
        self.assertEqual(actions[0], h.AnswerCallback("q1"))
        edit = actions[1]
        self.assertIsInstance(edit, h.EditMessage)
        self.assertEqual(edit.message_id, 77)
        self.assertIn("2/", edit.text)
        self.assertIn("\n1. ", edit.text)
        nav = edit.reply_markup["inline_keyboard"][-1]
        self.assertEqual(nav[0]["callback_data"], "v1:cl:1")
        self.assertTrue(all(b["callback_data"].endswith(":2") for b in buttons(edit.reply_markup)[:-3]
                            if b["callback_data"].startswith("v1:cs:")))

    def test_empty_customer_list(self):
        core_models.CustomerManualDebt.objects.all().delete()
        doc_models.DocOrder.objects.update(customer=None)
        core_models.Customer.objects.all().delete()
        (action,) = h.handle_update(message("/haridorlar"))
        self.assertEqual(action.text, h.NO_CUSTOMERS)
        self.assertIsNone(action.reply_markup)

    def test_search_by_name_any_order_and_phone(self):
        core_models.Customer.objects.create(first_name="Erkin", last_name="Valiyev", phone_number="+998 91 168-11-00")
        (by_name,) = h.handle_update(message("valiyev erkin"))
        self.assertIn("1. Erkin Valiyev", by_name.text)
        self.assertEqual(len(buttons(by_name.reply_markup)), 1)
        (by_phone,) = h.handle_update(message("1681100"))
        self.assertIn("Erkin Valiyev", by_phone.text)
        (none,) = h.handle_update(message("zzzzzz"))
        self.assertIn(h.NOTHING_FOUND, none.text)
        self.assertIsNone(none.reply_markup)

    # ---- card ----
    def test_customer_card_with_last_two_completed_orders(self):
        second = self.make_order(quantity=1, paid_amount=Decimal("10000"))
        self.complete(second)
        pending = self.make_order(quantity=1)
        actions = h.handle_update(callback(f"v1:cs:{self.customer.pk}:3"))
        card = actions[1]
        self.assertIsInstance(card, h.EditMessage)
        self.assertIn("👤 Ali Valiyev", card.text)
        self.assertIn("📞 —", card.text)
        self.assertIn("📍 —", card.text)
        self.assertIn(f"1) {second.waybill_number} ·", card.text)
        self.assertIn(f"2) {self.completed_order.waybill_number} ·", card.text)
        self.assertNotIn(pending.waybill_number, card.text)
        self.assertIn("jami 30 000 · to'langan 10 000 · qarz 20 000", card.text)
        rows = card.reply_markup["inline_keyboard"]
        self.assertEqual(rows[0], [{"text": f"📄 {second.waybill_number}", "callback_data": f"v1:wb:{second.pk}"}])
        self.assertEqual(rows[-1], [{"text": "◀️ Ro'yxatga", "callback_data": "v1:cl:3"}])

    def test_card_without_orders_and_empty_name(self):
        nameless = core_models.Customer.objects.create()
        card = h.handle_update(callback(f"v1:cs:{nameless.pk}:1"))[1]
        self.assertIn(f"👤 Ismsiz haridor #{nameless.pk}", card.text)
        self.assertIn("Buyurtmalar yo'q", card.text)
        self.assertIn("💰 Qarz: 0 so'm", card.text)

    def test_names_with_markup_characters_are_plain_text_and_cut(self):
        odd = core_models.Customer.objects.create(first_name="*Ali_", last_name="<b>Vali</b>" + "x" * 50)
        card = h.handle_update(callback(f"v1:cs:{odd.pk}:1"))[1]
        name_line = card.text.splitlines()[0]
        self.assertTrue(name_line.startswith("👤 *Ali_ <b>Vali</b>"))
        self.assertEqual(len(name_line), len("👤 ") + 40)
        self.assertTrue(name_line.endswith("…"))

    # ---- stale buttons ----
    def test_stale_or_bad_callbacks(self):
        self.assertEqual(h.handle_update(callback("v0:cl:1")), [h.AnswerCallback("q1", h.STALE_BUTTON)])
        self.assertEqual(h.handle_update(callback("v1:cl:abc")), [h.AnswerCallback("q1", h.STALE_BUTTON)])
        self.assertEqual(h.handle_update(callback(None)), [h.AnswerCallback("q1", h.STALE_BUTTON)])
        actions = h.handle_update(callback("v1:cs:999999:2"))
        self.assertEqual(actions[0], h.AnswerCallback("q1", h.CUSTOMER_NOT_FOUND))
        self.assertIsInstance(actions[1], h.EditMessage)
        self.assertEqual(h.handle_update(callback("v1:wb:999999")), [h.AnswerCallback("q1", h.WAYBILL_NOT_FOUND)])
        self.assertEqual(h.handle_update(callback(f"v1:wb:{self.pending_order.pk}")),
                         [h.AnswerCallback("q1", h.WAYBILL_NOT_FOUND)])
        self.assertEqual(h.handle_update(callback("v1:noop")), [h.AnswerCallback("q1")])

    def test_waybill_button(self):
        actions = h.handle_update(callback(f"v1:wb:{self.completed_order.pk}"))
        self.assertEqual(actions, [h.AnswerCallback("q1", h.WAYBILL_PREPARING),
                                   h.SendDocument(CHAT, self.completed_order.pk)])

    def test_today_report_on_demand(self):
        (action,) = h.handle_update(message("📊 Bugungi hisobot"))
        self.assertTrue(action.text.startswith("📊 Kunlik hisobot"))
        self.assertTrue(action.text.endswith(f"📅 {timezone.localdate():%d.%m.%Y} (hozirgacha)"))

    def test_callback_parser(self):
        self.assertEqual(keyboards.parse_callback("v1:cl:2"), ("cl", 2))
        self.assertEqual(keyboards.parse_callback("v1:cs:15:3"), ("cs", 15, 3))
        self.assertEqual(keyboards.parse_callback("v1:wb:7"), ("wb", 7))
        self.assertEqual(keyboards.parse_callback("v1:noop"), ("noop",))
        for bad in ("", "v1:cs:1", "v1:wb:-1", "v1:cl:1:2", "v1:wb:1 ", "v1:cl:9999999"):
            self.assertIsNone(keyboards.parse_callback(bad))


# ---------------- runner (Phase 6) and failure modes (Phase 7) ----------------

from src.services.telegram_bot import runner as bot_runner  # noqa: E402
from src.services.telegram_bot.api import TelegramAPI  # noqa: E402

OK = Result(True, "ok")
TOKEN = "123456789:" + "A" * 35


class ScriptedAPI:
    """Stands in for TelegramAPI: `results` maps a method name to a Result or a list of Results used in turn."""

    def __init__(self, token=TOKEN, **results):
        self.token = token
        self.results = results
        self.calls = []

    def refresh_token(self):
        return self.token

    def _answer(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))
        answer = self.results.get(name, Result(True, "ok", data=[] if name == "get_updates" else None))
        if isinstance(answer, list):
            return answer.pop(0) if answer else Result(True, "ok", data=[] if name == "get_updates" else None)
        return answer

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args, **kwargs: self._answer(name, *args, **kwargs)

    def names(self):
        return [name for name, _, _ in self.calls]


def updates(*items):
    return Result(True, "ok", data=list(items))


class RunnerTests(WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        self.recipient = core_models.TelegramRecipient.objects.create(name="Ega", chat_id=CHAT)
        self.t = 1000.0
        # inside TestCase's transaction these would close the test connection (Django's test client does the same)
        for name in ("close_old_connections", "connection"):
            patcher = mock.patch.object(bot_runner, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def runner(self, api):
        def sleep(seconds):
            self.t += seconds

        return bot_runner.BotRunner(api=api, sleep=sleep, clock=lambda: self.t)

    def state(self):
        return core_models.TelegramBotState.load()

    # 1 — no internet for hours
    def test_offline_backs_off_and_recovers(self):
        api = ScriptedAPI(get_updates=Result(False, "network", "x"))
        runner = self.runner(api)
        waits = [runner.run_once() for _ in range(7)]
        self.assertEqual(waits, [5, 10, 20, 40, 80, 120, 120])
        self.assertEqual(self.state().last_error, bot_runner.ERROR_OFFLINE)
        api.results["get_updates"] = updates()
        self.assertEqual(runner.run_once(), 0)
        self.assertEqual(runner.backoff, 0)
        self.assertEqual(self.state().last_error, "")

    def test_offline_at_start_delete_webhook_fails(self):
        api = ScriptedAPI(delete_webhook=Result(False, "network", "x"))
        runner = self.runner(api)
        self.assertEqual(runner.run_once(), 5)
        self.assertNotIn("get_updates", api.names())
        api.results["delete_webhook"] = OK
        runner.run_once()
        self.assertEqual(api.names().count("set_my_commands"), 1)

    # 6 — wrong token
    def test_wrong_token_waits_five_minutes_and_sends_nothing(self):
        api = ScriptedAPI(delete_webhook=Result(False, "unauthorized", "x"))
        runner = self.runner(api)
        with mock.patch.object(bot_runner.daily_report, "send_pending") as send_pending:
            self.assertEqual(runner.run_once(), bot_runner.UNAUTHORIZED_SLEEP)
            send_pending.assert_not_called()
        self.assertEqual(self.state().last_error, "Bot tokeni noto'g'ri")
        self.assertEqual(api.names(), ["delete_webhook"])
        response = self.client.get("/settings/telegram")
        self.assertContains(response, "Bot tokeni noto&#x27;g&#x27;ri")

    def test_no_token(self):
        api = ScriptedAPI(token="")
        runner = self.runner(api)
        self.assertEqual(runner.run_once(), bot_runner.NO_TOKEN_SLEEP)
        self.assertEqual(self.state().last_error, bot_runner.ERROR_NO_TOKEN)
        self.assertEqual(api.calls, [])

    # 7 — token changed on the settings page
    def test_token_change_picked_up_without_restart(self):
        session = mock.Mock()
        answer = mock.Mock(status_code=200, content=b"{}")
        answer.json.return_value = {"ok": True, "result": []}
        session.post.return_value = answer
        core_models.TelegramSettings.objects.update_or_create(singleton_key=1, defaults={"bot_token": TOKEN})
        runner = self.runner(TelegramAPI(session=session))
        runner.run_once()
        other = "987654321:" + "B" * 35
        core_models.TelegramSettings.objects.update(bot_token=other)
        runner.run_once()
        urls = [call.args[0] for call in session.post.call_args_list]
        self.assertTrue(any(u.endswith("/deleteWebhook") and "123456789:" in u for u in urls))
        self.assertTrue(any(u.endswith("/deleteWebhook") and "987654321:" in u for u in urls))
        self.assertIn("987654321:", urls[-1])

    # 8 — the same token runs somewhere else
    def test_conflict_409(self):
        state = self.state()
        state.last_update_id = 41
        state.save()
        api = ScriptedAPI(get_updates=Result(False, "conflict", "x"))
        runner = self.runner(api)
        self.assertEqual(runner.run_once(), bot_runner.CONFLICT_SLEEP)
        self.assertEqual(self.state().last_error, bot_runner.ERROR_CONFLICT)
        self.assertEqual(self.state().last_update_id, 41)
        runner.run_once()
        self.assertEqual(api.names().count("delete_webhook"), 2)  # a leftover webhook is removed again

    def test_single_instance_lock(self):
        import os
        from django.db import connection as test_connection

        key = 990000 + os.getpid() % 10000  # not shared with a test run of another process on the same server

        def held_by_anyone():
            with test_connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = %s", [key])
                return cursor.fetchone()[0]

        first, second = bot_runner.SingleInstanceLock(key=key), bot_runner.SingleInstanceLock(key=key)
        try:
            self.assertTrue(first.acquire())
            self.assertEqual(held_by_anyone(), 1)
            self.assertFalse(second.acquire())
            self.assertTrue(first.held())
            first.close()
            # released by pg_advisory_unlock at once, not whenever the server finishes ending the session
            self.assertEqual(held_by_anyone(), 0)
            self.assertTrue(second.acquire())
        finally:
            first.close()
            second.close()
        self.assertEqual(held_by_anyone(), 0)

    # 9 — Postgres restarts while the bot runs
    def test_database_down_then_back(self):
        api = ScriptedAPI()
        runner = self.runner(api)
        with mock.patch.object(core_models.TelegramBotState, "load", side_effect=OperationalError("down")):
            self.assertEqual(runner.run_once(), bot_runner.DB_DOWN_SLEEP)
        self.assertEqual(runner.run_once(), 0)

    # 10 — restart: old button presses are not processed again
    def test_offset_survives_restart(self):
        api = ScriptedAPI(get_updates=[updates({**message("/start"), "update_id": 5}),
                                       updates({**message("/start"), "update_id": 6})])
        runner = self.runner(api)
        runner.run_once()
        runner.run_once()
        self.assertEqual(self.state().last_update_id, 6)
        restarted = ScriptedAPI()
        self.runner(restarted).run_once()
        offsets = [kwargs["offset"] for name, _, kwargs in restarted.calls if name == "get_updates"]
        self.assertEqual(offsets, [7])

    # 15 / 16 — not modified and too old callbacks are ignored
    def test_not_modified_and_query_too_old_are_ignored(self):
        api = ScriptedAPI(
            get_updates=updates({**callback("v1:cl:1"), "update_id": 9}),
            edit_message_text=Result(False, "not_modified", "x"),
            answer_callback_query=Result(False, "query_too_old", "x"),
        )
        self.runner(api).run_once()
        self.assertIn("edit_message_text", api.names())
        self.assertNotIn("send_message", api.names())
        self.assertEqual(self.state().last_update_id, 9)

    def test_edit_failing_for_other_reason_sends_new_message(self):
        api = ScriptedAPI(get_updates=updates({**callback("v1:cl:1"), "update_id": 9}),
                          edit_message_text=Result(False, "bad_request", "x"))
        self.runner(api).run_once()
        self.assertIn("send_message", api.names())

    # 17 — PDF generation fails
    def test_pdf_failure_gives_friendly_message(self):
        api = ScriptedAPI(get_updates=updates({**callback(f"v1:wb:{self.completed_order.pk}"), "update_id": 3}))
        with mock.patch.object(bot_runner, "ensure_waybill_pdf", side_effect=RuntimeError("weasyprint")):
            self.assertEqual(self.runner(api).run_once(), 0)
        sent = [args for name, args, _ in api.calls if name == "send_message"]
        self.assertEqual(sent, [(CHAT, h.WAYBILL_FAILED)])
        self.assertNotIn("send_document", api.names())

    def test_waybill_sent_to_this_chat_and_repeat_press_ignored(self):
        api = ScriptedAPI()
        runner = self.runner(api)
        with mock.patch.object(bot_runner, "ensure_waybill_pdf", return_value="/media/docs/x.pdf"), \
                mock.patch.object(bot_runner, "waybill_file_path", return_value="/tmp/x.pdf"):
            runner.send_waybill(CHAT, self.completed_order.pk)
            self.t += 5
            runner.send_waybill(CHAT, self.completed_order.pk)
            self.t += 6
            runner.send_waybill(CHAT, self.completed_order.pk)
        docs = [(args, kwargs) for name, args, kwargs in api.calls if name == "send_document"]
        self.assertEqual(len(docs), 2)
        self.assertEqual(docs[0][0][0], CHAT)
        self.assertIn(f"Yuk xati {self.completed_order.waybill_number}", docs[0][0][2])
        self.assertEqual(api.names()[0], "send_chat_action")

    # 18 — 429
    def test_too_many_waits_retry_after(self):
        api = ScriptedAPI(get_updates=Result(False, "too_many", "x", retry_after=17))
        self.assertEqual(self.runner(api).run_once(), 17)

    # 19 — a handler raises
    def test_handler_exception_skips_update_and_advances_offset(self):
        api = ScriptedAPI(get_updates=updates({**message("/start"), "update_id": 11},
                                              {**message("/start"), "update_id": 12}))
        real = h.handle_update
        calls = []

        def flaky(update):
            calls.append(update["update_id"])
            if update["update_id"] == 11:
                raise ValueError("boom")
            return real(update)

        with mock.patch.object(bot_runner.handlers, "handle_update", side_effect=flaky), \
                self.assertLogs("src.services.telegram_bot.runner", "ERROR") as logs:
            self.assertEqual(self.runner(api).run_once(), 0)
        self.assertEqual(calls, [11, 12])
        self.assertEqual(self.state().last_update_id, 12)
        self.assertIn("update 11 failed (ValueError)", logs.output[0])
        self.assertNotIn("/start", logs.output[0])

    def test_daily_report_runs_once_a_minute(self):
        api = ScriptedAPI()
        runner = self.runner(api)
        with mock.patch.object(bot_runner.daily_report, "send_pending",
                               return_value=bot_runner.daily_report.SendOutcome()) as send_pending:
            runner.run_once()
            self.t += 30
            runner.run_once()
            self.t += 31
            runner.run_once()
        self.assertEqual(send_pending.call_count, 2)

    def test_heartbeat_at_most_every_30_seconds(self):
        runner = self.runner(ScriptedAPI())
        with mock.patch.object(core_models.TelegramBotState.objects, "filter",
                               wraps=core_models.TelegramBotState.objects.filter):
            runner.run_once()
            first = self.state().last_seen_at
            self.t += 10
            runner.run_once()
            self.assertEqual(self.state().last_seen_at, first)
            self.t += 25
            runner.run_once()
            self.assertGreater(self.state().last_seen_at, first)

    def test_run_forever_stops_on_signal(self):
        runner = self.runner(ScriptedAPI())
        runs = []

        def once():
            runs.append(1)
            if len(runs) == 3:
                runner.request_stop()
            return 0

        with mock.patch.object(runner, "run_once", side_effect=once), mock.patch.object(bot_runner.signal, "signal"):
            runner.run_forever()
        self.assertEqual(len(runs), 3)

    def test_run_forever_survives_unexpected_loop_error(self):
        runner = self.runner(ScriptedAPI())
        runs = []

        def once():
            runs.append(1)
            if len(runs) == 1:
                raise RuntimeError("x")
            runner.request_stop()
            return 0

        with mock.patch.object(runner, "run_once", side_effect=once), mock.patch.object(bot_runner.signal, "signal"):
            runner.run_forever()
        self.assertEqual(len(runs), 2)

    def test_run_once_command(self):
        from django.core.management import call_command
        from io import StringIO

        core_models.TelegramSettings.objects.update_or_create(singleton_key=1, defaults={"bot_token": ""})
        out = StringIO()
        call_command("run_telegram_bot", "--once", stdout=out)
        self.assertIn("Bitta aylanish tugadi", out.getvalue())


class TelegramSettingsBotBlocksTests(WebFixtureTestCase):
    URL = "/settings/telegram"

    def test_settings_shows_bot_stopped_when_no_heartbeat(self):
        response = self.client.get(self.URL)
        self.assertContains(response, "To'xtagan")
        self.assertContains(response, "hali yo'q")
        state = core_models.TelegramBotState.load()
        state.last_seen_at = timezone.now() - timedelta(minutes=5)
        state.save()
        self.assertContains(self.client.get(self.URL), "To'xtagan")
        state.last_seen_at = timezone.now() - timedelta(seconds=40)
        state.save()
        self.assertContains(self.client.get(self.URL), "Ishlayapti")

    def test_settings_shows_recipient_error(self):
        core_models.TelegramRecipient.objects.create(
            name="Sherik", chat_id=77, last_error="Qabul qiluvchi botni bloklagan yoki unga /start yozmagan.",
            last_error_at=timezone.now())
        core_models.TelegramRecipient.objects.create(name="Ega", chat_id=78, last_ok_at=timezone.now())
        response = self.client.get(self.URL)
        self.assertContains(response, "botni bloklagan")
        self.assertContains(response, "✓ ")

    def test_daily_report_table(self):
        recipient = core_models.TelegramRecipient.objects.create(name="Ega", chat_id=78)
        today = timezone.localdate()
        core_models.DailyReportDelivery.objects.create(report_date=today, recipient=recipient, status="pending",
                                                       attempts=2)
        core_models.DailyReportDelivery.objects.create(report_date=today - timedelta(days=1), recipient=recipient,
                                                       status="failed", last_error="Bloklagan")
        response = self.client.get(self.URL)
        self.assertContains(response, "Kutilmoqda (2 urinish)")
        self.assertContains(response, "Bloklagan")

    def test_send_now_marks_pending_without_sending_from_web(self):
        core_models.TelegramRecipient.objects.create(name="Ega", chat_id=78)
        core_models.TelegramRecipient.objects.create(name="Off", chat_id=79, is_active=False)
        with mock.patch("requests.post") as post, mock.patch("requests.Session.post") as session_post, \
                mock.patch("requests.get") as get:
            response = self.client.post(self.URL, {"action": "send_report_now"})
        self.assertEqual(response.status_code, 302)
        post.assert_not_called()
        session_post.assert_not_called()
        get.assert_not_called()
        rows = core_models.DailyReportDelivery.objects.all()
        self.assertEqual([(r.recipient.chat_id, r.status, r.report_date) for r in rows],
                         [(78, "pending", timezone.localdate())])

    def test_send_now_superuser_only(self):
        from django.contrib.auth import get_user_model
        seller = get_user_model().objects.create_user(username="s", password="pass12345", role="seller")
        core_models.TelegramRecipient.objects.create(name="Ega", chat_id=78)
        self.client.force_login(seller)
        self.client.post(self.URL, {"action": "send_report_now"})
        self.assertFalse(core_models.DailyReportDelivery.objects.exists())


class BotNotInWebProcessTests(TestCase):
    def test_web_code_never_imports_the_runner(self):
        import subprocess
        import sys
        code = ("import os, sys, django; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development');"
                "django.setup(); import config.urls, config.wsgi;"
                "print('src.services.telegram_bot.runner' in sys.modules)")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "False", out.stderr[-500:])
