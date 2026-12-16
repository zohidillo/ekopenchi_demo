"""Linking Telegram chats to customers on the web (src/services/telegram_bot/linking.py and its pages)."""
import threading
import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

import src.core.models as core_models
from src.apps.tests.base import shown_text
from src.apps.tests.test_customer_bot import CustomerBotBase, message
from src.services.telegram_bot import handlers as h
from src.services.telegram_bot import linking
from src.services.telegram_bot.api import Result

REQUESTS_URL = "/customers/telegram-requests/"
NEW_CHAT = 8008
Request = core_models.TelegramLinkRequest


class LinkingBase(CustomerBotBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.unlinked = self.new_customer(first_name="Dilshod", last_name="Karimov", phone="90 123 45 67")
        self.request = Request.objects.create(chat_id=NEW_CHAT, tg_name="Dilshod K", tg_username="dilshod",
                                              phone="998901234567", phone_verified=True)

    def link_post(self, customer, request=None, **extra):
        return self.client.post(REQUESTS_URL, {"action": "link", "request_id": (request or self.request).pk,
                                               "customer": customer.pk, **extra})

    def seller(self):
        user = get_user_model().objects.create_user(username="sotuvchi", password="pass12345")
        self.client.force_login(user)
        return user


class LinkingPageTests(LinkingBase):
    def test_link_from_requests_page(self):
        self.add_manual_debt(self.unlinked, "1250000")
        response = self.client.get(REQUESTS_URL)
        self.assertContains(response, "Dilshod K")
        self.assertContains(response, "@dilshod")
        self.assertContains(response, "tasdiqlangan")

        response = self.link_post(self.unlinked)
        self.assertRedirects(response, REQUESTS_URL)
        link = core_models.CustomerTelegram.objects.get(customer=self.unlinked)
        self.assertEqual((link.chat_id, link.tg_name, link.tg_username, link.linked_by), (NEW_CHAT, "Dilshod K",
                                                                                          "dilshod", self.user))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "linked")
        note = core_models.CustomerNotification.objects.get(customer=self.unlinked)
        self.assertEqual((note.kind, note.status), ("linked", "pending"))
        self.assertEqual(note.text, "Siz Dilshod Karimov sifatida ulandingiz. Umumiy qarzingiz: 1 250 000 so'm.\n"
                                    "Pastdagi tugmalar: 💰 Qarzim, 🧾 Xaridlarim, 💵 To'lovlarim.")
        # from now on the chat gets the customer menu
        (action,) = h.handle_update(message("💰 Qarzim", chat_id=NEW_CHAT))
        self.assertTrue(action.text.startswith("💰 Umumiy qarzingiz: 1 250 000 so'm"))
        self.assertNotContains(self.client.get(REQUESTS_URL), "Dilshod K")

    def test_link_rejects_staff_chat(self):
        staff_request = Request.objects.create(chat_id=5001, tg_name="Ega")
        response = self.link_post(self.unlinked, request=staff_request, follow=True)
        self.assertIn("do'kon xodimiga tegishli", shown_text(response))
        self.assertFalse(core_models.CustomerTelegram.objects.filter(customer=self.unlinked).exists())
        with self.assertRaises(linking.LinkError) as caught:
            linking.link_customer(5001, self.unlinked, self.user)
        self.assertEqual(caught.exception.code, "staff")

    def test_link_replace_requires_confirm(self):
        # Erkin is linked to CUSTOMER_CHAT; linking the new chat to him asks first and changes nothing
        response = self.link_post(self.erkin)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Almashtirish")
        self.assertContains(response, "boshqa Telegram hisobga ulangan (Erkin V.)")
        self.assertEqual(core_models.CustomerTelegram.objects.get(customer=self.erkin).chat_id, 6006)
        self.assertEqual(Request.objects.get(pk=self.request.pk).status, "pending")

        self.link_post(self.erkin, replace="1")
        self.assertEqual(core_models.CustomerTelegram.objects.get(customer=self.erkin).chat_id, NEW_CHAT)
        self.assertEqual(Request.objects.get(chat_id=6006).status, "pending")  # the old chat can be linked again
        self.assertEqual(h.resolve_role(6006)[0], "guest")

    # failure mode 10
    def test_same_chat_linked_twice_is_refused(self):
        taken = Request.objects.create(chat_id=6116, tg_name="x")  # the chat of self.other
        response = self.link_post(self.unlinked, request=taken, follow=True)
        self.assertIn("boshqa haridorga ulangan: Boshqa Haridor", shown_text(response))
        self.assertEqual(core_models.CustomerTelegram.objects.get(chat_id=6116).customer, self.other)
        self.assertFalse(core_models.CustomerTelegram.objects.filter(customer=self.unlinked).exists())

    def test_unlink_returns_request_to_pending(self):
        self.link_post(self.unlinked)
        core_models.CustomerNotification.objects.all().delete()
        response = self.client.post(f"/customers/{self.unlinked.pk}/telegram", {"action": "unlink"})
        self.assertRedirects(response, f"/customers/{self.unlinked.pk}#telegram", fetch_redirect_response=False)
        self.assertFalse(core_models.CustomerTelegram.objects.filter(customer=self.unlinked).exists())
        self.assertEqual(Request.objects.get(pk=self.request.pk).status, "pending")
        self.assertFalse(core_models.CustomerNotification.objects.exists())  # nothing is sent to the chat
        self.assertEqual(h.handle_update(message("💰 Qarzim", chat_id=NEW_CHAT))[0].text, h.GUEST_WAITING)

    def test_non_superuser_cannot_link(self):
        self.seller()
        response = self.link_post(self.unlinked, follow=True)
        self.assertIn("faqat administrator", shown_text(response))
        response = self.client.post(f"/customers/{self.erkin.pk}/telegram", {"action": "unlink"}, follow=True)
        self.assertIn("faqat administrator", shown_text(response))
        self.client.post(REQUESTS_URL, {"action": "reject", "request_id": self.request.pk})
        self.assertFalse(core_models.CustomerTelegram.objects.filter(customer=self.unlinked).exists())
        self.assertTrue(core_models.CustomerTelegram.objects.filter(customer=self.erkin).exists())
        self.assertEqual(Request.objects.get(pk=self.request.pk).status, "pending")
        page = self.client.get(REQUESTS_URL)
        self.assertContains(page, "faqat administrator ulay oladi")
        self.assertNotContains(page, 'value="link"')
        self.assertFalse(linking.can_manage_customer_telegram(get_user_model().objects.get(username="sotuvchi")))

    def test_suggestion_by_verified_phone(self):
        self.add_manual_debt(self.unlinked, "1250000")
        response = self.client.get(REQUESTS_URL)
        self.assertContains(response, "Mos keldi:")
        self.assertContains(response, "Dilshod Karimov</a> · qarz 1,250,000")
        self.assertContains(response, f'name="customer" value="{self.unlinked.pk}"')  # pre-selected
        self.assertEqual(linking.suggestions_for([self.request]), {self.request.pk: self.unlinked})

    def test_unverified_phone_is_not_suggested(self):
        Request.objects.filter(pk=self.request.pk).update(phone_verified=False)
        self.request.refresh_from_db()
        self.assertEqual(linking.suggestions_for([self.request]), {})
        self.assertNotContains(self.client.get(REQUESTS_URL), "Mos keldi:")

    def test_linked_customer_is_not_suggested_again(self):
        Request.objects.filter(pk=self.request.pk).update(phone="998911681100")  # Erkin's number, already linked
        self.request.refresh_from_db()
        self.assertEqual(linking.suggestions_for([self.request]), {})

    def test_reject_request(self):
        response = self.client.post(REQUESTS_URL, {"action": "reject", "request_id": self.request.pk}, follow=True)
        self.assertIn("So'rov rad etildi.", shown_text(response))
        self.assertEqual(Request.objects.get(pk=self.request.pk).status, "rejected")
        self.assertContains(self.client.get(REQUESTS_URL + "?status=rejected"), "Dilshod K")

    def test_empty_state_names_the_bot(self):
        Request.objects.all().delete()
        core_models.TelegramSettings.objects.update_or_create(singleton_key=1, defaults={"bot_token": "1:x"})
        with mock.patch("src.services.telegram.check_telegram_token", return_value=(True, "@ekopen_shop_bot")) as getme:
            self.client.get(REQUESTS_URL)
            response = self.client.get(REQUESTS_URL)
        self.assertContains(response, "Yangi so'rov yo'q.")
        self.assertContains(response, "@ekopen_shop_bot")
        self.assertEqual(getme.call_count, 1)  # cached

    def test_pending_badge_count_query_cached(self):
        Request.objects.create(chat_id=9100)
        with CaptureQueriesContext(connection) as first:
            response = self.client.get("/customers/list")
        self.assertContains(response, '<span class="badge badge-sm badge-primary rail-hide ml-auto">2</span>', html=False)
        with CaptureQueriesContext(connection) as second:
            self.client.get("/customers/list")
        count_sql = [q["sql"] for q in first.captured_queries if "telegram_link_requests" in q["sql"]]
        self.assertEqual(len(count_sql), 1)
        self.assertFalse([q for q in second.captured_queries if "telegram_link_requests" in q["sql"]])
        self.link_post(self.unlinked)  # linking clears the cached count
        self.assertNotContains(self.client.get("/customers/list"), "rail-hide ml-auto\">2<")


class CustomerPageTests(LinkingBase):
    def test_customer_page_states(self):
        page = self.client.get(f"/customers/{self.unlinked.pk}")
        self.assertContains(page, "Ulanmagan")
        self.assertContains(page, "✓ Mos keldi · Dilshod K")  # the phone match is offered first
        self.client.post(f"/customers/{self.unlinked.pk}/telegram", {"action": "link", "request_id": self.request.pk})
        page = self.client.get(f"/customers/{self.unlinked.pk}")
        self.assertContains(page, "Ulangan")
        self.assertContains(page, "Sinov xabari")
        self.assertContains(page, "Ulanish")  # the "linked" message in the last notifications
        self.assertContains(page, "Navbatda")
        core_models.CustomerTelegram.objects.filter(customer=self.unlinked).update(is_blocked=True)
        self.assertContains(self.client.get(f"/customers/{self.unlinked.pk}"), "Botni bloklagan")

    def test_test_message_marks_blocked(self):
        with mock.patch("src.apps.core.views.customers.telegram.is_telegram_reachable", return_value=True), \
                mock.patch("src.services.telegram_bot.api.TelegramAPI.send_message",
                           return_value=Result(False, "blocked", "x")):
            response = self.client.post(f"/customers/{self.erkin.pk}/telegram", {"action": "test"}, follow=True)
        self.assertIn("Haridor botni bloklagan", shown_text(response))
        self.assertTrue(core_models.CustomerTelegram.objects.get(customer=self.erkin).is_blocked)
        with mock.patch("src.apps.core.views.customers.telegram.is_telegram_reachable", return_value=True), \
                mock.patch("src.services.telegram_bot.api.TelegramAPI.send_message", return_value=Result(True, "ok")):
            response = self.client.post(f"/customers/{self.erkin.pk}/telegram", {"action": "test"}, follow=True)
        self.assertIn("Sinov xabari haridorga yuborildi.", shown_text(response))
        self.assertFalse(core_models.CustomerTelegram.objects.get(customer=self.erkin).is_blocked)

    def test_customer_list_telegram_filter_keeps_search_and_sorting(self):
        core_models.CustomerTelegram.objects.filter(customer=self.other).update(is_blocked=True)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get("/customers/list?telegram=linked&o=-total_debt")
        names = [c.first_name for c in response.context["object_list"]]
        self.assertEqual(sorted(names), ["Boshqa", "Erkin"])
        self.assertContains(response, 'title="Telegram: ulangan"')
        self.assertContains(response, 'title="Telegram: botni bloklagan"')
        self.assertContains(response, "telegram=unlinked&amp;o=-total_debt")
        response = self.client.get("/customers/list?telegram=unlinked&search=Dilshod")
        self.assertEqual([c.first_name for c in response.context["object_list"]], ["Dilshod"])
        response = self.client.get("/customers/list?telegram=blocked")
        self.assertEqual([c.first_name for c in response.context["object_list"]], ["Boshqa"])
        for _ in range(10):
            self.new_customer(first_name="Yangi", phone="")
        with CaptureQueriesContext(connection) as more:
            self.client.get("/customers/list?telegram=linked&o=-total_debt")
        self.assertEqual(len(queries), len(more))  # no query per row

    def test_staff_settings_refuse_customer_chat(self):
        response = self.client.post("/settings/telegram", {"action": "add_recipient", "name": "Sotuvchi",
                                                           "chat_id": "6006"})
        self.assertIn("Bu Telegram hisob haridorga ulangan", shown_text(response))
        self.assertFalse(core_models.TelegramRecipient.objects.filter(chat_id=6006).exists())
        recipient = core_models.TelegramRecipient.objects.create(name="Eski", chat_id=6116, is_active=False)
        response = self.client.post("/settings/telegram", {"action": "toggle_recipient",
                                                           "recipient_id": recipient.pk}, follow=True)
        self.assertIn("haridorga ulangan", shown_text(response))
        self.assertFalse(core_models.TelegramRecipient.objects.get(pk=recipient.pk).is_active)


# failure mode 11
class ConcurrentLinkTests(TransactionTestCase):
    def test_two_staff_press_link_at_the_same_time(self):
        user = get_user_model().objects.create_superuser(username="admin2", password="x")
        first = core_models.Customer.objects.create(first_name="Birinchi")
        second = core_models.Customer.objects.create(first_name="Ikkinchi")
        request = Request.objects.create(chat_id=NEW_CHAT, tg_name="Hisob")
        results = {}
        real_notify = linking.notify_linked

        def slow_notify(customer, by):
            time.sleep(0.5)  # keeps the first transaction open while the second press arrives
            return real_notify(customer, by)

        def press(name, customer):
            try:
                linking.link_customer(Request.objects.get(pk=request.pk), customer, user)
                results[name] = "ok"
            except linking.LinkError as error:
                results[name] = error.code
            finally:
                connection.close()

        with mock.patch.object(linking, "notify_linked", side_effect=slow_notify):
            one = threading.Thread(target=press, args=("one", first))
            two = threading.Thread(target=press, args=("two", second))
            one.start()
            time.sleep(0.15)
            two.start()
            one.join(10)
            two.join(10)
        self.assertEqual(sorted(results.values()), ["ok", "stale"])
        self.assertEqual(core_models.CustomerTelegram.objects.count(), 1)
        self.assertEqual(core_models.CustomerTelegram.objects.get().customer, first)
        # only the winner's "Siz … sifatida ulandingiz" is queued
        self.assertEqual(list(core_models.CustomerNotification.objects.values_list("customer_id", "kind")),
                         [(first.pk, "linked")])


class TimeAgoFilterTests(LinkingBase):
    def test_time_ago_in_uzbek(self):
        from datetime import timedelta

        from django.utils import timezone

        from src.documents.templatetags.custom_filters import time_ago_uz

        now = timezone.now()
        self.assertEqual(time_ago_uz(now - timedelta(seconds=20)), "hozirgina")
        self.assertEqual(time_ago_uz(now - timedelta(minutes=5)), "5 daqiqa oldin")
        old = now - timedelta(days=3)
        self.assertEqual(time_ago_uz(old), timezone.localtime(old).strftime("%d.%m.%Y %H:%M"))
        self.assertEqual(time_ago_uz(None), "")
        self.assertNotContains(self.client.get(REQUESTS_URL), " ago")
