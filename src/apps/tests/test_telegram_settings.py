from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.db import IntegrityError, transaction

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase, shown_text
from src.services.telegram import get_telegram_bot_token

URL = "/settings/telegram"
FAKE_TOKEN = "123456789:" + "A" * 35
OTHER_TOKEN = "987654321:" + "B" * 35


def messages_of(response):
    return " | ".join(str(message) for message in get_messages(response.wsgi_request))


def fake_response(status_code=200, payload=None):
    response = mock.Mock()
    response.status_code = status_code
    response.content = b"{}"
    response.json.return_value = payload if payload is not None else {}
    return response


class TelegramSettingsTests(WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        # the seed migration may copy API_TOKEN from the developer's .env.dev: tests never rely on a real token
        core_models.TelegramSettings.objects.update(bot_token="")

    def set_token(self, token):
        row = core_models.TelegramSettings.load()
        row.bot_token = token
        row.save()
        return row

    def test_telegram_page_superuser_only(self):
        User = get_user_model()
        seller = User.objects.create_user(username="seller", password="pass12345", role="seller")
        self.client.force_login(seller)

        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/home")
        self.assertIn("faqat administrator", messages_of(response))

        response = self.client.post(URL, {"action": "save", "bot_token": FAKE_TOKEN})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(get_telegram_bot_token(), "")

        self.client.force_login(self.user)
        self.assertEqual(self.client.get(URL).status_code, 200)

        self.client.logout()
        response = self.client.get(URL)
        self.assertEqual(response.headers["Location"], f"/?next={URL}")

    def test_telegram_page_never_shows_full_token(self):
        self.set_token(FAKE_TOKEN)

        response = self.client.get(URL)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, FAKE_TOKEN)
        self.assertNotContains(response, FAKE_TOKEN[:12])
        self.assertContains(response, "••••••••" + FAKE_TOKEN[-4:])
        self.assertContains(response, 'type="password"')

    def test_telegram_token_save_valid(self):
        response = self.client.post(URL, {"action": "save", "bot_token": FAKE_TOKEN}, follow=True)

        self.assertRedirects(response, URL)
        self.assertIn("Token saqlandi", messages_of(response))
        self.assertEqual(get_telegram_bot_token(), FAKE_TOKEN)
        row = core_models.TelegramSettings.objects.get(singleton_key=1)
        self.assertEqual(row.modified_by, self.user)
        self.assertNotContains(response, FAKE_TOKEN)

        response = self.client.post(URL, {"action": "save", "bot_token": OTHER_TOKEN}, follow=True)
        self.assertEqual(get_telegram_bot_token(), OTHER_TOKEN)
        self.assertEqual(core_models.TelegramSettings.objects.count(), 1)

    def test_telegram_token_invalid_format_rejected(self):
        self.set_token(FAKE_TOKEN)
        for bad in ("abc", "123:short", "12345:" + "A" * 35, FAKE_TOKEN + " x"):
            with self.subTest(token=bad):
                response = self.client.post(URL, {"action": "save", "bot_token": bad}, follow=True)
                self.assertIn("Token formati noto'g'ri", shown_text(response))
        self.assertEqual(get_telegram_bot_token(), FAKE_TOKEN)

    def test_telegram_empty_input_keeps_old_token(self):
        self.set_token(FAKE_TOKEN)

        response = self.client.post(URL, {"action": "save", "bot_token": "   "}, follow=True)

        self.assertIn("Token o'zgarmadi", messages_of(response))
        self.assertEqual(get_telegram_bot_token(), FAKE_TOKEN)

    def test_telegram_check_success(self):
        self.set_token(FAKE_TOKEN)
        payload = {"ok": True, "result": {"id": 1, "is_bot": True, "username": "ekopen_test_bot"}}
        with mock.patch("src.services.telegram.requests.get", return_value=fake_response(200, payload)) as get:
            response = self.client.post(URL, {"action": "check"}, follow=True)

        self.assertRedirects(response, URL)
        self.assertIn("Bot ishlayapti: @ekopen_test_bot", messages_of(response))
        get.assert_called_once()
        self.assertIn(f"/bot{FAKE_TOKEN}/getMe", get.call_args.args[0])
        self.assertEqual(get.call_args.kwargs.get("timeout"), 5)

    def test_telegram_check_network_error_message(self):
        self.set_token(FAKE_TOKEN)
        with mock.patch("src.services.telegram.requests.get", side_effect=requests.ConnectionError("boom")):
            response = self.client.post(URL, {"action": "check"}, follow=True)
        self.assertIn("Telegram bilan bog'lanib bo'lmadi", messages_of(response))
        self.assertNotIn(FAKE_TOKEN, messages_of(response))

        with mock.patch("src.services.telegram.requests.get",
                        return_value=fake_response(401, {"ok": False, "description": "Unauthorized"})):
            response = self.client.post(URL, {"action": "check"}, follow=True)
        self.assertIn("Token noto'g'ri yoki bot o'chirilgan", messages_of(response))

        self.set_token("")
        with mock.patch("src.services.telegram.requests.get") as get:
            response = self.client.post(URL, {"action": "check"}, follow=True)
        self.assertIn("Token kiritilmagan", messages_of(response))
        get.assert_not_called()

    def test_telegram_settings_is_singleton(self):
        core_models.TelegramSettings.load()
        self.assertEqual(core_models.TelegramSettings.objects.count(), 1)
        self.assertEqual(core_models.TelegramSettings.load().pk, core_models.TelegramSettings.load().pk)

        with self.assertRaises(IntegrityError), transaction.atomic():
            core_models.TelegramSettings.objects.create(singleton_key=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            core_models.TelegramSettings.objects.create(singleton_key=2)

    def test_get_telegram_bot_token_returns_empty_when_not_set(self):
        core_models.TelegramSettings.objects.all().delete()
        self.assertEqual(get_telegram_bot_token(), "")

        core_models.TelegramSettings.load()
        self.assertEqual(get_telegram_bot_token(), "")
        self.assertEqual(core_models.TelegramSettings.load().masked_token, "")
