"""The web "Telegramga yuborish" button sends the waybill to the sale's customer (never to staff)."""
from unittest import mock

import requests
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext

import src.core.models as core_models
from src.apps.tests.test_customer_bot import CustomerBotBase
from src.apps.tests.test_telegram_waybill import FAKE_TOKEN, fake_response, offline, online, send_url
from src.services.telegram import REACHABLE_CACHE_KEY

OFFLINE_NOTE = "Internet yo'q — bosilsa yuk xati navbatga qo'yiladi, internet kelganda yuboriladi"
QUEUED = "Internet yo'q — yuk xati navbatga qo'yildi, internet kelganda yuboriladi."

STATUS_URL = "/api/telegram/status/"
SESSION_POST = "src.services.telegram_bot.api.requests.Session.post"


class SendButtonTests(CustomerBotBase):
    def setUp(self):
        super().setUp()
        cache.delete(REACHABLE_CACHE_KEY)
        core_models.TelegramSettings.objects.update_or_create(singleton_key=1, defaults={"bot_token": FAKE_TOKEN})
        core_models.TelegramRecipient.objects.create(name="Sherik", chat_id=222)
        self.order = self.sell(self.erkin, 2)
        core_models.CustomerNotification.objects.all().delete()  # the automatic send of the sale is not tested here

    def test_send_button_goes_to_order_customer_only(self):
        with mock.patch(SESSION_POST, return_value=fake_response(200)) as post:
            response = self.client.post(send_url(self.order))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"detail": "Yuk xati haridorga yuborildi."})
        (call,) = post.call_args_list
        self.assertTrue(call.args[0].endswith("/sendDocument"))
        self.assertEqual(call.kwargs["data"]["chat_id"], 6006)  # Erkin's chat, not the staff 5001 / 222
        self.assertIn(f"Yuk xati {self.order.waybill_number}", call.kwargs["data"]["caption"])
        row = core_models.CustomerNotification.objects.get()
        self.assertEqual((row.kind, row.status, row.doc_order_id, row.created_by), ("waybill", "sent", self.order.pk,
                                                                                    self.user))
        self.assertIsNotNone(core_models.CustomerTelegram.objects.get(customer=self.erkin).last_ok_at)

    def test_send_button_not_linked_409(self):
        with mock.patch(SESSION_POST) as post:
            response = self.client.post(send_url(self.completed_order))  # Ali Valiyev has no Telegram
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"detail": "Haridor hali botga ulanmagan.", "fields": {}})
        post.assert_not_called()

    def test_send_button_blocked_409(self):
        core_models.CustomerTelegram.objects.filter(customer=self.erkin).update(is_blocked=True)
        with mock.patch(SESSION_POST) as post:
            response = self.client.post(send_url(self.order))
        self.assertEqual((response.status_code, response.json()["detail"]), (409, "Haridor botni bloklagan."))
        post.assert_not_called()

    def test_telegram_says_blocked_marks_the_customer(self):
        answer = fake_response(403, {"ok": False, "description": "Forbidden: bot was blocked by the user"})
        with mock.patch(SESSION_POST, return_value=answer):
            response = self.client.post(send_url(self.order))
        self.assertEqual(response.status_code, 409)
        self.assertTrue(core_models.CustomerTelegram.objects.get(customer=self.erkin).is_blocked)

    def test_send_button_offline_enqueues_202(self):
        leaking_url = f"https://api.telegram.org/bot{FAKE_TOKEN}/sendDocument"
        with mock.patch(SESSION_POST, side_effect=requests.ConnectionError(f"Failed to connect to {leaking_url}")):
            response = self.client.post(send_url(self.order))
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["detail"], QUEUED)
        self.assertNotIn(FAKE_TOKEN[:12], response.content.decode())
        row = core_models.CustomerNotification.objects.get()
        self.assertEqual((row.status, row.created_by, row.doc_order_id), ("pending", self.user, self.order.pk))

    def test_known_offline_queues_at_once_without_trying(self):
        cache.set(REACHABLE_CACHE_KEY, False)  # what the buttons showed: "Internet yo'q"
        with mock.patch(SESSION_POST) as post:
            response = self.client.post(send_url(self.order))
        self.assertEqual((response.status_code, response.json()["detail"]), (202, QUEUED))
        post.assert_not_called()
        row = core_models.CustomerNotification.objects.get()
        self.assertEqual((row.kind, row.status, row.doc_order_id), ("waybill", "pending", self.order.pk))

    def test_known_offline_still_refuses_unlinked_and_blocked(self):
        cache.set(REACHABLE_CACHE_KEY, False)
        core_models.CustomerTelegram.objects.filter(customer=self.erkin).update(is_blocked=True)
        with mock.patch(SESSION_POST) as post:
            blocked = self.client.post(send_url(self.order))
            unlinked = self.client.post(send_url(self.completed_order))
        self.assertEqual((blocked.status_code, blocked.json()["detail"]), (409, "Haridor botni bloklagan."))
        self.assertEqual((unlinked.status_code, unlinked.json()["detail"]), (409, "Haridor hali botga ulanmagan."))
        post.assert_not_called()
        self.assertFalse(core_models.CustomerNotification.objects.exists())

    def test_telegram_down_enqueues_and_other_errors_hide_the_token(self):
        with mock.patch(SESSION_POST, return_value=fake_response(500, {"ok": False})):
            self.assertEqual(self.client.post(send_url(self.order)).status_code, 202)
        leaking = fake_response(400, {"ok": False, "description": f"Bad Request: see bot{FAKE_TOKEN}"})
        with mock.patch(SESSION_POST, return_value=leaking):
            response = self.client.post(send_url(self.order))
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(FAKE_TOKEN[:12], response.content.decode())
        self.assertEqual(response.json()["detail"], "Telegram xato qaytardi.")

    def test_no_token_400(self):
        core_models.TelegramSettings.objects.update(bot_token="")
        response = self.client.post(send_url(self.order))
        self.assertEqual((response.status_code, response.json()["detail"]), (400, "Bot tokeni kiritilmagan"))

    def test_status_per_order(self):
        with online():
            state = self.client.get(f"{STATUS_URL}?order={self.order.pk}").json()
            many = self.client.get(f"{STATUS_URL}?orders={self.order.pk},{self.completed_order.pk},999999").json()
        self.assertEqual({k: state[k] for k in ("online", "configured", "customer_linked", "customer_blocked",
                                                "customer_name", "reason", "can_send")},
                         {"online": True, "configured": True, "customer_linked": True, "customer_blocked": False,
                          "customer_name": "Erkin Valiyev", "reason": "", "can_send": True})
        self.assertEqual(set(many["orders"]), {str(self.order.pk), str(self.completed_order.pk)})
        self.assertEqual(many["orders"][str(self.completed_order.pk)]["reason"], "Haridor hali botga ulanmagan")
        self.assertEqual(state["note"], "")

    def test_offline_keeps_the_button_enabled_for_a_linked_customer(self):
        core_models.CustomerTelegram.objects.filter(customer=self.other).update(is_blocked=True)
        blocked_order = self.sell(self.other, 1)
        ids = f"{self.order.pk},{self.completed_order.pk},{blocked_order.pk}"
        with offline():
            state = self.client.get(f"{STATUS_URL}?order={self.order.pk}").json()
            many = self.client.get(f"{STATUS_URL}?orders={ids}").json()
        self.assertEqual((state["online"], state["reason"], state["can_send"], state["note"]),
                         (False, "", True, OFFLINE_NOTE))
        self.assertEqual({pk: (row["reason"], row["can_send"], row["note"]) for pk, row in many["orders"].items()}, {
            str(self.order.pk): ("", True, OFFLINE_NOTE),
            str(self.completed_order.pk): ("Haridor hali botga ulanmagan", False, ""),
            str(blocked_order.pk): ("Haridor botni bloklagan", False, "")})

    def test_no_token_disables_the_button_online_or_offline(self):
        core_models.TelegramSettings.objects.update(bot_token="")
        for network in (online, offline):
            cache.delete(REACHABLE_CACHE_KEY)
            with self.subTest(network=network.__name__), network():
                state = self.client.get(f"{STATUS_URL}?order={self.order.pk}").json()
                self.assertEqual((state["reason"], state["can_send"], state["note"]),
                                 ("Bot tokeni kiritilmagan", False, ""))

    def test_sales_list_telegram_state_no_n_plus_1(self):
        def list_queries():
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get("/document/sales/list")
            return len(queries), response

        few, response = list_queries()
        self.assertContains(response, f'data-tg="linked" data-order-id="{self.order.pk}" disabled')
        self.assertContains(response, f'data-tg="none" data-order-id="{self.completed_order.pk}" disabled')
        self.assertContains(response, 'data-tip="Haridor hali botga ulanmagan"')
        for _ in range(5):
            self.sell(self.erkin, 1)
            self.sell(self.other, 1)
        core_models.CustomerTelegram.objects.filter(customer=self.other).update(is_blocked=True)
        many, response = list_queries()
        self.assertEqual(few, many)
        self.assertContains(response, 'data-tg="blocked"')
        ids = ",".join(str(pk) for pk in self.erkin.doc_orders.values_list("pk", flat=True))
        with CaptureQueriesContext(connection) as queries, online():
            self.client.get(f"{STATUS_URL}?orders={ids}")
        self.assertLessEqual(len([q for q in queries.captured_queries if "doc_orders" in q["sql"]]), 1)

    def test_receipt_shows_customer_telegram_state(self):
        page = self.client.get(f"/document/sales/update/{self.order.pk}")
        self.assertContains(page, "Telegram: ulangan")
        self.assertContains(page, 'class="js-tg-last mt-2 hidden')  # no message for this sale yet
        page = self.client.get(f"/document/sales/update/{self.completed_order.pk}")
        self.assertContains(page, "Telegram: ulanmagan")
        self.assertContains(page, f'href="/customers/{self.customer.pk}#telegram" class="link link-primary text-xs">Ulash')
        self.assertContains(page, 'data-tip="Haridor hali botga ulanmagan"')
        core_models.CustomerTelegram.objects.filter(customer=self.erkin).update(is_blocked=True)
        self.assertContains(self.client.get(f"/document/sales/update/{self.order.pk}"), "Telegram: bloklagan")

    def test_receipt_shows_the_automatic_send(self):
        core_models.CustomerNotification.objects.create(customer=self.erkin, kind="waybill", doc_order=self.order,
                                                        text="x")
        self.assertContains(self.client.get(f"/document/sales/update/{self.order.pk}"),
                            "Yuk xati navbatda: internet kelganda yuboriladi")
        core_models.CustomerNotification.objects.update(status="sent")
        self.assertContains(self.client.get(f"/document/sales/update/{self.order.pk}"),
                            "Yuk xati haridorning Telegramiga yuborildi")

    def test_seller_sees_no_link_shortcut(self):
        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_user(username="sotuvchi", password="x"))
        page = self.client.get(f"/document/sales/update/{self.completed_order.pk}")
        self.assertContains(page, "Telegram: ulanmagan")
        self.assertNotContains(page, "#telegram\" class=\"link link-primary text-xs\">Ulash")
