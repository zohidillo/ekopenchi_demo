import os
from unittest import mock

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import Client

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase, shown_text
from src.services.telegram import (
    build_waybill_caption, is_telegram_reachable, telegram_status, send_document, REACHABLE_CACHE_KEY,
)
from src.services.waybill import waybill_file_path

SETTINGS_URL = "/settings/telegram"
STATUS_URL = "/api/telegram/status/"
FAKE_TOKEN = "123456789:" + "A" * 35


def send_url(order):
    return f"/api/sales/send-waybill-telegram/{order.pk}"


def messages_of(response):
    return " | ".join(str(message) for message in get_messages(response.wsgi_request))


def fake_response(status_code=200, payload=None):
    response = mock.Mock()
    response.status_code = status_code
    response.content = b"{}"
    response.json.return_value = payload if payload is not None else {"ok": status_code == 200}
    return response


def online():
    return mock.patch("src.services.telegram.requests.get", return_value=fake_response(200))


def offline():
    return mock.patch("src.services.telegram.requests.get", side_effect=requests.ConnectionError("boom"))


class TelegramWaybillTests(WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        core_models.TelegramSettings.objects.update(bot_token="")

    def set_token(self, token=FAKE_TOKEN):
        row = core_models.TelegramSettings.load()
        row.bot_token = token
        row.save()

    def add_recipient(self, name, chat_id, is_active=True):
        return core_models.TelegramRecipient.objects.create(
            name=name, chat_id=chat_id, is_active=is_active, created_by=self.user)

    def ready(self):
        """Token set, two active recipients and one inactive."""
        self.set_token()
        self.owner = self.add_recipient("Ega", 111)
        self.partner = self.add_recipient("Sherik", 222)
        self.inactive = self.add_recipient("Eski", 333, is_active=False)

    # --- panel -----------------------------------------------------------------------------------------------------

    def test_recipient_add_toggle_delete_superuser_only(self):
        User = get_user_model()
        seller = User.objects.create_user(username="seller", password="pass12345", role="seller")
        self.client.force_login(seller)
        response = self.client.post(SETTINGS_URL, {"action": "add_recipient", "name": "Ega", "chat_id": "111"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/home")
        self.assertFalse(core_models.TelegramRecipient.objects.exists())

        self.client.force_login(self.user)
        response = self.client.post(
            SETTINGS_URL, {"action": "add_recipient", "name": "  Ega ", "chat_id": "111"}, follow=True)
        self.assertRedirects(response, SETTINGS_URL)
        self.assertIn("Qabul qiluvchi qo'shildi", messages_of(response))
        recipient = core_models.TelegramRecipient.objects.get()
        self.assertEqual((recipient.name, recipient.chat_id, recipient.is_active), ("Ega", 111, True))
        self.assertEqual(recipient.created_by, self.user)
        self.assertContains(response, "Ega")
        self.assertContains(response, "111")

        response = self.client.post(
            SETTINGS_URL, {"action": "toggle_recipient", "recipient_id": recipient.pk}, follow=True)
        self.assertIn("Qabul qiluvchi o'chirildi: Ega", messages_of(response))
        recipient.refresh_from_db()
        self.assertFalse(recipient.is_active)
        self.assertEqual(recipient.modified_by, self.user)
        response = self.client.post(
            SETTINGS_URL, {"action": "toggle_recipient", "recipient_id": recipient.pk}, follow=True)
        self.assertIn("Qabul qiluvchi yoqildi: Ega", messages_of(response))
        recipient.refresh_from_db()
        self.assertTrue(recipient.is_active)

        response = self.client.post(SETTINGS_URL, {"action": "delete_recipient", "recipient_id": 999999})
        self.assertEqual(response.status_code, 404)
        response = self.client.post(
            SETTINGS_URL, {"action": "delete_recipient", "recipient_id": recipient.pk}, follow=True)
        self.assertIn("Qabul qiluvchi o'chirildi", messages_of(response))
        self.assertFalse(core_models.TelegramRecipient.objects.exists())

    def test_recipient_duplicate_chat_id_rejected(self):
        self.add_recipient("Ega", 111)
        response = self.client.post(
            SETTINGS_URL, {"action": "add_recipient", "name": "Sherik", "chat_id": "111"}, follow=True)
        self.assertIn("Bu ID allaqachon qo'shilgan.", shown_text(response))
        self.assertEqual(core_models.TelegramRecipient.objects.count(), 1)

    def test_recipient_invalid_chat_id_rejected(self):
        for chat_id in ("", "0", "abc", "1.5"):
            with self.subTest(chat_id=chat_id):
                response = self.client.post(
                    SETTINGS_URL, {"action": "add_recipient", "name": "Ega", "chat_id": chat_id}, follow=True)
                self.assertIn("Telegram ID noto'g'ri.", shown_text(response))
        response = self.client.post(
            SETTINGS_URL, {"action": "add_recipient", "name": "   ", "chat_id": "111"}, follow=True)
        self.assertIn("Ism majburiy.", shown_text(response))
        self.assertFalse(core_models.TelegramRecipient.objects.exists())

        response = self.client.post(
            SETTINGS_URL, {"action": "add_recipient", "name": "Guruh", "chat_id": "-100123"}, follow=True)
        self.assertIn("Qabul qiluvchi qo'shildi", messages_of(response))
        self.assertTrue(core_models.TelegramRecipient.objects.filter(chat_id=-100123).exists())

    # --- status ----------------------------------------------------------------------------------------------------

    def test_status_offline_when_telegram_unreachable(self):
        self.ready()
        with offline() as get:
            self.assertFalse(is_telegram_reachable())
            response = self.client.get(STATUS_URL)
        get.assert_called()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "online": False, "configured": True, "recipients": 2, "reason": "Kompyuterda internet yo'q"})

        self.client.logout()
        self.assertEqual(self.client.get(STATUS_URL).status_code, 401)

    def test_status_reasons_token_and_recipients(self):
        with online():
            self.assertEqual(telegram_status()["reason"], "Bot tokeni kiritilmagan")
            self.set_token()
            self.assertEqual(telegram_status()["reason"], "Faol qabul qiluvchi yo'q")
            self.add_recipient("Eski", 333, is_active=False)
            self.assertEqual(telegram_status()["reason"], "Faol qabul qiluvchi yo'q")
            self.add_recipient("Ega", 111)
            status = self.client.get(STATUS_URL).json()
        self.assertEqual(status, {"online": True, "configured": True, "recipients": 1, "reason": ""})

    def test_status_is_cached_30_seconds(self):
        with online() as get:
            self.assertTrue(is_telegram_reachable())
            self.assertTrue(is_telegram_reachable())
            self.client.get(STATUS_URL)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs.get("timeout"), 3)
        self.assertEqual(get.call_args.args[0], "https://api.telegram.org")

        with mock.patch("src.services.telegram.cache.set") as cache_set, mock.patch(
                "src.services.telegram.cache.get", return_value=None), online():
            is_telegram_reachable()
        self.assertEqual(cache_set.call_args.args, (REACHABLE_CACHE_KEY, True, 30))

    # --- send ------------------------------------------------------------------------------------------------------

    def test_send_waybill_requires_completed_order(self):
        self.ready()
        with online(), mock.patch("src.services.telegram.requests.post") as post:
            response = self.client.post(send_url(self.pending_order))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "Faqat yakunlangan buyurtmaning yuk xatini yuborish mumkin.")
        post.assert_not_called()
        self.assertEqual(self.client.post("/api/sales/send-waybill-telegram/999999").status_code, 404)

    # the send itself (to the sale's customer, not to staff) is tested in test_customer_send_button.py

    def test_send_waybill_requires_login_and_csrf(self):
        self.ready()
        self.client.logout()
        with online(), mock.patch("src.services.telegram.requests.post") as post:
            response = self.client.post(send_url(self.completed_order))
        self.assertIn(response.status_code, (401, 403))
        post.assert_not_called()

        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        with online(), mock.patch("src.services.telegram.requests.post") as post:
            response = strict.post(send_url(self.completed_order))
        self.assertEqual(response.status_code, 403)
        post.assert_not_called()

        # GET is not allowed: sending happens only through POST
        self.client.force_login(self.user)
        with online(), mock.patch("src.services.telegram.requests.post") as post:
            self.assertEqual(self.client.get(send_url(self.completed_order)).status_code, 405)
        post.assert_not_called()

    def test_get_waybill_endpoint_unchanged(self):
        response = self.client.get(f"/api/sales/get-waybill/{self.completed_order.pk}")
        self.assertEqual(response.status_code, 200)
        expected = f"/media/docs/waybill_{self.completed_order.waybill_number}.pdf"
        self.assertEqual(response.json(), {"waybill_path": expected})
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.waybill_path, expected)
        self.assertEqual(self.client.get("/api/sales/get-waybill/999999").status_code, 404)

    def test_waybill_path_cannot_escape_media_root(self):
        for bad in ("/media/../config/settings/base.py", "../manage.py", "/etc/passwd", "docs/../../manage.py", "",
                    "/media/docs/no_such_file.pdf"):
            with self.subTest(path=bad):
                with self.assertRaises(FileNotFoundError) as caught:
                    waybill_file_path(bad)
                self.assertEqual(str(caught.exception), "Yuk xati fayli topilmadi.")

        self.client.get(f"/api/sales/get-waybill/{self.completed_order.pk}")
        self.completed_order.refresh_from_db()
        resolved = waybill_file_path(self.completed_order.waybill_path)
        self.assertTrue(resolved.startswith(os.path.normpath(settings.MEDIA_ROOT) + os.sep))
        self.assertEqual(waybill_file_path(resolved), resolved)
        self.assertEqual(waybill_file_path(f"docs/waybill_{self.completed_order.waybill_number}.pdf"), resolved)

        self.assertEqual(send_document(111, "/media/docs/no_such_file.pdf", "x"),
                         (False, "Yuk xati fayli topilmadi."))

    def test_caption_contains_order_data(self):
        order = doc_models.DocOrder.objects.select_related("customer").get(pk=self.completed_order.pk)
        caption = build_waybill_caption(order)
        self.assertLessEqual(len(caption), 1024)
        self.assertIn(f"Yuk xati {order.waybill_number}", caption)
        self.assertIn("Haridor: Ali Valiyev", caption)
        self.assertIn(f"Sana: {order.added_at.strftime('%d.%m.%Y')}", caption)
        self.assertIn("Jami: 30 000.00 so'm", caption)
        self.assertIn("To'landi: 10 000.00 so'm", caption)
        self.assertIn("Qarz: 20 000.00 so'm", caption)
        self.assertNotIn("<", caption)

        order.customer = None
        self.assertIn("Haridor: -", build_waybill_caption(order))

    def test_order_pages_contain_telegram_button_only_for_completed_orders(self):
        response = self.client.get(f"/document/sales/update/{self.completed_order.pk}")
        self.assertContains(response, 'class="js-send-telegram')
        self.assertContains(response, "Telegramga yuborish")
        self.assertContains(response, f'data-order-id="{self.completed_order.pk}" disabled')
        self.assertContains(response, "/api/telegram/status/")
        self.assertContains(response, "X-CSRFToken")

        response = self.client.get(f"/document/sales/update/{self.pending_order.pk}")
        self.assertNotContains(response, 'class="js-send-telegram')

        response = self.client.get("/document/sales/list")
        completed = doc_models.DocOrder.objects.filter(status="completed").count()
        self.assertEqual(response.content.decode().count('class="js-send-telegram'), completed)
        self.assertContains(response, 'id="telegram-csrf"')

    def test_test_message_to_recipient(self):
        self.ready()
        with online(), mock.patch("src.services.telegram.requests.post", return_value=fake_response(200)) as post:
            response = self.client.post(
                SETTINGS_URL, {"action": "test_recipient", "recipient_id": self.owner.pk}, follow=True)
        self.assertIn("Sinov xabari yuborildi: Ega", messages_of(response))
        self.assertTrue(post.call_args.args[0].endswith("/sendMessage"))
        self.assertEqual(post.call_args.kwargs["data"], {"chat_id": 111, "text": "Ekopen CRM: sinov xabari"})
        self.assertNotContains(response, FAKE_TOKEN)

        blocked = fake_response(403, {"ok": False, "description": "Forbidden: bot was blocked by the user"})
        with online(), mock.patch("src.services.telegram.requests.post", return_value=blocked):
            response = self.client.post(
                SETTINGS_URL, {"action": "test_recipient", "recipient_id": self.owner.pk}, follow=True)
        self.assertIn("Qabul qiluvchi botni bloklagan yoki unga /start yozmagan.", messages_of(response))

        cache.clear()
        with offline(), mock.patch("src.services.telegram.requests.post") as post:
            response = self.client.post(
                SETTINGS_URL, {"action": "test_recipient", "recipient_id": self.owner.pk}, follow=True)
        self.assertIn("Kompyuterda internet yo'q.", messages_of(response))
        post.assert_not_called()

        response = self.client.post(SETTINGS_URL, {"action": "test_recipient", "recipient_id": 999999})
        self.assertEqual(response.status_code, 404)
