"""Customer notification queue (src/services/telegram_bot/customer_notify.py): what is queued, when, and how the bot
sends it — offline, blocked, expired, switched off, rolled back."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import transaction
from django.utils import timezone

import src.core.models as core_models
from src.apps.tests.test_customer_bot import CUSTOMER_CHAT, STAFF, CustomerBotBase, message
from src.apps.tests.test_telegram_bot import ScriptedAPI, updates
from src.services.manual_debt import delete_manual_debt
from src.services.telegram_bot import customer_notify as cn
from src.services.telegram_bot import daily_report
from src.services.telegram_bot import handlers as h
from src.services.telegram_bot import keyboards
from src.services.telegram_bot import runner as bot_runner
from src.services.telegram_bot.api import Result

Notification = core_models.CustomerNotification


class NotifyBase(CustomerBotBase):
    def setUp(self):
        super().setUp()
        for target, value in (("ensure_waybill_pdf", "/media/docs/x.pdf"), ("waybill_file_path", "/tmp/x.pdf")):
            patcher = mock.patch(f"src.services.waybill.{target}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def rows(self, **filters):
        return list(Notification.objects.filter(customer=self.erkin, **filters).order_by("id"))

    def send(self, api=None, now=None):
        api = api or ScriptedAPI()
        return api, cn.send_pending_customer_notifications(api, now or timezone.now())

    def link_row(self):
        return core_models.CustomerTelegram.objects.get(pk=self.link.pk)


class QueueTests(NotifyBase):
    def test_sale_completion_enqueues_waybill_for_linked_customer(self):
        order = self.sell(self.erkin, 4, paid=Decimal("200000"))
        (row,) = self.rows()
        self.assertEqual((row.kind, row.status, row.doc_order_id, row.created_by_id), ("waybill", "pending", order.pk, None))
        self.assertIn(f"Yuk xati {order.waybill_number}", row.text)
        self.assertIn("Jami: 1 000 000.00 so'm", row.text)
        self.assertIn("To'landi: 200 000.00 so'm", row.text)
        self.assertIn("Qarz: 800 000.00 so'm", row.text)

        api, outcome = self.send()
        self.assertEqual(outcome.sent, 1)
        (call,) = [c for c in api.calls if c[0] == "send_document"]
        self.assertEqual(call[1], (CUSTOMER_CHAT, "/tmp/x.pdf", row.text))
        row.refresh_from_db()
        self.assertEqual(row.status, "sent")
        self.assertIsNotNone(row.sent_at)
        self.assertIsNotNone(self.link_row().last_ok_at)

    def test_unlinked_customer_gets_nothing_and_no_error(self):
        order = self.sell(self.customer, 2)  # the fixture customer has no Telegram
        self.assertTrue(order.is_completed)
        self.assertFalse(Notification.objects.filter(customer=self.customer).exists())
        self.assertEqual(cn.enqueue_waybill(order).reason, cn.REASON_NOT_LINKED)

    # failure mode 5
    def test_blocked_customer_marks_failed_and_sets_blocked(self):
        self.sell(self.erkin, 1)
        self.sell(self.erkin, 1)
        api, outcome = self.send(ScriptedAPI(send_document=Result(False, "blocked", "x")))
        self.assertEqual(api.names().count("send_document"), 1)  # the second row fails without calling Telegram
        self.assertEqual([r.status for r in self.rows()], ["failed", "failed"])
        self.assertEqual({r.last_error for r in self.rows()}, {cn.ERROR_BLOCKED})
        link = self.link_row()
        self.assertTrue(link.is_blocked)
        self.assertEqual(link.last_error, "Haridor botni bloklagan")
        # the next sale still completes; nothing is queued while he blocks the bot
        order = self.sell(self.erkin, 1)
        self.assertTrue(order.is_completed)
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(cn.enqueue_waybill(order).reason, cn.REASON_BLOCKED)

    def test_chat_not_found_counts_as_blocked(self):
        self.sell(self.erkin, 1)
        self.send(ScriptedAPI(send_document=Result(False, "chat_not_found", "x")))
        self.assertTrue(self.link_row().is_blocked)

    def test_customer_returns_clears_blocked(self):
        core_models.CustomerTelegram.objects.filter(pk=self.link.pk).update(is_blocked=True, last_error="x")
        h.handle_update(message("💰 Qarzim", chat_id=CUSTOMER_CHAT))
        self.assertFalse(self.link_row().is_blocked)
        self.sell(self.erkin, 1)
        self.assertEqual(len(self.rows(status="pending")), 1)

    # failure mode 7
    def test_offline_keeps_pending_and_sends_later(self):
        self.sell(self.erkin, 1)
        self.add_manual_debt(self.erkin, "1000")
        _, outcome = self.send(ScriptedAPI(send_document=Result(False, "network", "x")))
        self.assertEqual(outcome.stopped_by.kind, "network")
        first, second = self.rows()
        self.assertEqual((first.status, first.attempts, second.status, second.attempts), ("pending", 1, "pending", 0))
        api, outcome = self.send()
        self.assertEqual(outcome.sent, 2)
        self.assertEqual(api.names(), ["send_chat_action", "send_document", "send_message"])  # oldest first

    def test_too_many_and_server_errors_keep_pending(self):
        self.add_manual_debt(self.erkin, "1000")
        for kind in ("server", "too_many", "unauthorized", "conflict"):
            self.send(ScriptedAPI(send_message=Result(False, kind, "x")))
        (row,) = self.rows()
        self.assertEqual((row.status, row.attempts), ("pending", 4))

    def test_bad_request_gives_up_after_max_attempts(self):
        self.add_manual_debt(self.erkin, "1000")
        for _ in range(cn.MAX_ATTEMPTS):
            self.send(ScriptedAPI(send_message=Result(False, "bad_request", "x")))
        self.assertEqual(self.rows()[0].status, "failed")

    def test_pdf_failure_retries_then_fails(self):
        self.sell(self.erkin, 1)
        with mock.patch("src.services.waybill.ensure_waybill_pdf", side_effect=RuntimeError("weasyprint")), \
                self.assertLogs("src.services.telegram_bot.customer_notify", "ERROR"):
            for _ in range(cn.MAX_ATTEMPTS):
                api, _ = self.send()
        self.assertNotIn("send_document", api.names())
        (row,) = self.rows()
        self.assertEqual((row.status, row.last_error), ("failed", cn.ERROR_PDF))

    def test_unlinked_after_queueing_fails_quietly(self):
        self.sell(self.erkin, 1)
        core_models.CustomerTelegram.objects.filter(pk=self.link.pk).delete()
        api, _ = self.send()
        self.assertEqual(api.calls, [])
        self.assertEqual(self.rows()[0].last_error, cn.ERROR_UNLINKED)

    # failure mode 8
    def test_old_pending_notifications_expire(self):
        self.add_manual_debt(self.erkin, "1000")
        self.add_manual_debt(self.erkin, "2000")
        old, recent = self.rows()
        now = timezone.now()
        Notification.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=8))
        Notification.objects.filter(pk=recent.pk).update(created_at=now - timedelta(days=3))  # laptop off 3 days
        api, outcome = self.send(now=now)
        old.refresh_from_db()
        recent.refresh_from_db()
        self.assertEqual((old.status, old.last_error), ("failed", cn.ERROR_EXPIRED))
        self.assertEqual(recent.status, "sent")
        self.assertEqual(api.names(), ["send_message"])

    def test_rollback_enqueues_nothing(self):
        order = self.make_order(quantity=1, customer=self.erkin)
        order.status = "completed"
        order.save()
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.complete(order)
                self.assertEqual(len(self.rows()), 1)  # queued inside the sale's transaction...
                raise RuntimeError("the view failed after complete_order")
        self.assertEqual(self.rows(), [])  # ...and gone with it
        order.refresh_from_db()
        self.assertFalse(order.is_completed)

    def test_notification_failure_never_breaks_the_sale(self):
        with mock.patch.object(cn, "enqueue_waybill", side_effect=RuntimeError("bug")), \
                self.assertLogs("src.services.telegram_bot.customer_notify", "WARNING") as logs:
            order = self.sell(self.erkin, 1)
        self.assertTrue(order.is_completed)
        self.assertEqual(self.customer_debt(self.erkin), Decimal("250000"))
        self.assertIn("(sale: RuntimeError)", logs.output[0])
        self.assertNotIn("Erkin", logs.output[0])


class TextTests(NotifyBase):
    def test_payment_notification_text_has_remaining_debt(self):
        order = self.sell(self.erkin, 7)  # 1 750 000
        Notification.objects.all().delete()
        self.pay(self.erkin, "300000", order=order)
        (row,) = self.rows()
        self.assertEqual(row.kind, "payment")
        self.assertEqual(row.created_by, self.user)
        self.assertEqual(row.text, f"✅ To'lov qabul qilindi: 300 000 so'm ({order.waybill_number} uchun). "
                                   "Qolgan qarzingiz: 1 450 000 so'm.")
        self.add_manual_debt(self.erkin, "50000")
        self.pay(self.erkin, "1500000")
        self.assertEqual(self.rows()[-1].text,
                         "✅ To'lov qabul qilindi: 1 500 000 so'm (qo'shimcha qarz uchun). Qarzingiz yo'q.")

    def test_return_notification_text(self):
        order = self.sell(self.erkin, 4, paid=Decimal("400000"))  # 1 000 000, 600 000 owed
        Notification.objects.all().delete()
        self.return_items(order, 1)
        self.assertEqual(self.rows()[-1].text, (
            f"↩️ Qaytarish: {order.waybill_number} bo'yicha 250 000 so'm. Qarzdan ayirildi: 250 000 so'm. "
            "Qolgan qarzingiz: 350 000 so'm."))
        self.return_items(order, 2)  # 500 000 back: 350 000 off the debt, 150 000 in cash
        self.assertEqual(self.rows()[-1].text, (
            f"↩️ Qaytarish: {order.waybill_number} bo'yicha 500 000 so'm. Qarzdan ayirildi: 350 000 so'm. "
            "Sizga qaytariladigan pul: 150 000 so'm. Qarzingiz yo'q."))

    def test_manual_debt_added_and_cancelled_texts(self):
        self.sell(self.erkin, 1)
        Notification.objects.all().delete()
        manual = self.add_manual_debt(self.erkin, "150000", note="Zaryadlovchi,\n2-do'kon")
        date = timezone.localdate().strftime("%d.%m.%Y")
        self.assertEqual(self.rows()[-1].text, f"➕ Qo'shimcha qarz yozildi: 150 000 so'm — Zaryadlovchi, 2-do'kon "
                                               f"({date}). Umumiy qarzingiz: 400 000 so'm.")
        delete_manual_debt(manual_debt=manual, user=self.user)
        self.assertEqual(self.rows()[-1].text, f"➖ Qo'shimcha qarz bekor qilindi: 150 000 so'm — Zaryadlovchi, "
                                               f"2-do'kon ({date}). Umumiy qarzingiz: 250 000 so'm.")

    def test_notification_switches_off(self):
        core_models.TelegramSettings.objects.update_or_create(singleton_key=1, defaults={
            "notify_waybill_on_sale": False, "notify_payment": False, "notify_return": False,
            "notify_manual_debt": False})
        order = self.sell(self.erkin, 2)
        self.pay(self.erkin, "1000", order=order)
        self.return_items(order, 1)
        self.add_manual_debt(self.erkin, "1000")
        self.assertEqual(self.rows(), [])
        core_models.TelegramSettings.objects.update(notify_payment=True)
        self.pay(self.erkin, "1000", order=order)
        self.assertEqual([r.kind for r in self.rows()], ["payment"])

    def test_linked_message_is_sent_with_the_customer_menu(self):
        cn.enqueue_text(self.erkin, "linked", cn.linked_text(self.erkin, Decimal("0")))
        api, _ = self.send()
        (call,) = api.calls
        self.assertEqual(call[1], (CUSTOMER_CHAT, "Siz Erkin Valiyev sifatida ulandingiz. Qarzingiz yo'q.\n"
                                                  "Pastdagi tugmalar: 💰 Qarzim, 🧾 Xaridlarim, 💵 To'lovlarim.",
                                   keyboards.customer_menu()))


class RunnerQueueTests(NotifyBase):
    def setUp(self):
        super().setUp()
        self.t = 1000.0
        for name in ("close_old_connections", "connection"):
            patcher = mock.patch.object(bot_runner, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def runner(self, api):
        return bot_runner.BotRunner(api=api, sleep=lambda s: None, clock=lambda: self.t)

    def poll_timeouts(self, api):
        return [kwargs["timeout"] for name, _, kwargs in api.calls if name == "get_updates"]

    def test_short_poll_while_queue_not_empty(self):
        self.sell(self.erkin, 1)
        api = ScriptedAPI(send_document=Result(False, "network", "x"), get_updates=updates())
        runner = self.runner(api)
        runner.run_once()  # offline for the PDF: still pending -> come back in 5 s
        api.results["send_document"] = Result(True, "ok")
        runner.run_once()  # sent -> the queue is empty -> the normal 25 s poll
        self.assertEqual(self.poll_timeouts(api), [5, 25])
        self.assertEqual(self.rows()[0].status, "sent")

    def test_429_pauses_customer_messages_for_retry_after(self):
        self.add_manual_debt(self.erkin, "1000")
        api = ScriptedAPI(send_message=Result(False, "too_many", "x", retry_after=30))
        runner = self.runner(api)
        runner.run_once()
        runner.run_once()
        self.assertEqual(api.names().count("send_message"), 1)
        self.t += 31
        runner.run_once()
        self.assertEqual(api.names().count("send_message"), 2)

    # failure mode 14
    def test_daily_report_goes_only_to_staff(self):
        now = timezone.make_aware(timezone.datetime.combine(timezone.localdate(), timezone.datetime.min.time())
                                  ) + timedelta(hours=23, minutes=5)
        core_models.TelegramBotState.objects.update_or_create(singleton_key=1)
        core_models.TelegramBotState.objects.update(added_at=now - timedelta(days=30))
        core_models.TelegramRecipient.objects.update(added_at=now - timedelta(days=30))
        daily_report.ensure_deliveries(now)
        recipients = set(core_models.DailyReportDelivery.objects.values_list("recipient__chat_id", flat=True))
        self.assertEqual(recipients, {STAFF})
        Notification.objects.all().delete()
        api = ScriptedAPI()
        daily_report.send_pending(api, now)
        chats = {args[0] for name, args, _ in api.calls if name == "send_message"}
        self.assertEqual(chats, {STAFF})
        self.assertNotIn(CUSTOMER_CHAT, chats)


class SwitchesPageTests(NotifyBase):
    def test_switches_saved_on_settings_page_superuser_only(self):
        page = self.client.get("/settings/telegram")
        self.assertContains(page, "5. Haridorlarga xabarlar")
        self.assertContains(page, "Botga ulangan haridorlar: <b>2</b>", html=False)
        response = self.client.post("/settings/telegram", {"action": "save_switches", "notify_payment": "on",
                                                           "notify_return": "on"})
        self.assertRedirects(response, "/settings/telegram#customer-notify", fetch_redirect_response=False)
        row = core_models.TelegramSettings.load()
        self.assertEqual((row.notify_waybill_on_sale, row.notify_payment, row.notify_return, row.notify_manual_debt),
                         (False, True, True, False))
        self.assertEqual(row.modified_by, self.user)
        self.sell(self.erkin, 1)
        self.assertEqual(self.rows(), [])  # the sale's waybill is switched off now

        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_user(username="sotuvchi", password="x"))
        self.client.post("/settings/telegram", {"action": "save_switches", "notify_waybill_on_sale": "on"})
        self.assertFalse(core_models.TelegramSettings.load().notify_waybill_on_sale)


class RobustnessTests(NotifyBase):
    def setUp(self):
        super().setUp()
        for name in ("close_old_connections", "connection"):
            patcher = mock.patch.object(bot_runner, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def runner(self, api):
        return bot_runner.BotRunner(api=api, sleep=lambda s: None, clock=lambda: 1000.0)

    def test_a_broken_queue_never_stops_polling(self):
        api = ScriptedAPI(get_updates=updates({**message("/start", chat_id=STAFF), "update_id": 30}))
        with mock.patch.object(cn, "send_pending_customer_notifications", side_effect=ValueError("bug")), \
                self.assertLogs("src.services.telegram_bot.runner", "ERROR") as logs:
            self.assertEqual(self.runner(api).run_once(), 0)
        self.assertIn("get_updates", api.names())
        self.assertIn("customer notifications failed (ValueError)", logs.output[0])
        self.assertEqual(core_models.TelegramBotState.load().last_update_id, 30)

    def test_send_view_unlinked_meanwhile_is_409(self):
        from src.apps.tests.test_telegram_waybill import FAKE_TOKEN, send_url

        order = self.sell(self.erkin, 1)
        core_models.TelegramSettings.objects.update_or_create(singleton_key=1, defaults={"bot_token": FAKE_TOKEN})
        real = cn.order_telegram_states

        def then_unlinked(ids):
            states = real(ids)
            core_models.CustomerTelegram.objects.filter(customer=self.erkin).delete()
            return states

        with mock.patch.object(cn, "order_telegram_states", side_effect=then_unlinked):
            response = self.client.post(send_url(order))
        self.assertEqual((response.status_code, response.json()["detail"]), (409, "Haridor hali botga ulanmagan."))
