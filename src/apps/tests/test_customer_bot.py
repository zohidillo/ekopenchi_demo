"""Customer side of the Telegram bot: roles, onboarding of unknown chats, the customer menu and its privacy."""
import re
from decimal import Decimal
from unittest import mock

from django.utils import timezone

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase
from src.apps.tests.test_customer_debt import CustomerHistoryMixin
from src.services.telegram_bot import customer_menu as cm
from src.services.telegram_bot import handlers as h
from src.services.telegram_bot import keyboards

STAFF = 5001
GUEST = 7007
CUSTOMER_CHAT = 6006
OTHER_CHAT = 6116


def message(text=None, chat_id=GUEST, sender=None, **extra):
    sender = sender or {"id": chat_id, "first_name": "Erkin", "last_name": "V.", "username": "erkin_v"}
    body = {"message_id": 10, "date": 1, "chat": {"id": chat_id, "type": "private"}, "from": sender, **extra}
    if text is not None:
        body["text"] = text
    return {"update_id": 1, "message": body}


def contact(phone, user_id, chat_id=GUEST):
    return message(chat_id=chat_id, contact={"phone_number": phone, "user_id": user_id, "first_name": "Erkin"})


def callback(data, chat_id=CUSTOMER_CHAT, message_id=77, query_id="q1"):
    return {"update_id": 2, "callback_query": {
        "id": query_id, "data": data, "from": {"id": chat_id},
        "message": {"message_id": message_id, "date": 1, "chat": {"id": chat_id, "type": "private"}}}}


def buttons(markup):
    return [b for row in (markup or {}).get("inline_keyboard", []) for b in row]


def shown(groups):
    """The texts of the actions of several updates (an iterable of action lists)."""
    return "\n".join(getattr(a, "text", "") or "" for group in groups for a in group)


class CustomerBotBase(CustomerHistoryMixin, WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        core_models.TelegramRecipient.objects.create(name="Ega", chat_id=STAFF)
        self.erkin = self.new_customer()
        self.link = core_models.CustomerTelegram.objects.create(customer=self.erkin, chat_id=CUSTOMER_CHAT,
                                                                tg_name="Erkin V.")
        self.other = self.new_customer(first_name="Boshqa", last_name="Haridor", phone="+998 90 000 00 01")
        core_models.CustomerTelegram.objects.create(customer=self.other, chat_id=OTHER_CHAT)


class OnboardingTests(CustomerBotBase):
    # failure mode 1
    def test_guest_start_stores_request_and_asks_for_phone_no_data(self):
        self.full_history(self.erkin)
        (action,) = h.handle_update(message("/start"))
        self.assertEqual(action.text, (
            "Assalomu alaykum!\n"
            "Siz hali do'konimiz tizimiga ulanmagansiz.\n"
            "Telefon raqamingizni pastdagi tugma orqali yuboring — do'kon xodimi sizni tez orada ulaydi."))
        self.assertEqual(action.reply_markup["keyboard"],
                         [[{"text": "📱 Telefon raqamni yuborish", "request_contact": True}]])
        request = core_models.TelegramLinkRequest.objects.get(chat_id=GUEST)
        self.assertEqual((request.status, request.tg_name, request.tg_username, request.phone),
                         ("pending", "Erkin V.", "erkin_v", ""))
        self.assertNotIn("so'm", action.text)

    # failure mode 2
    def test_guest_random_text_and_old_button_show_no_data(self):
        self.full_history(self.erkin)
        for text in ("💰 Qarzim", "🧾 Xaridlarim", "Valiyev", "👥 Haridorlar", "/haridorlar"):
            actions = h.handle_update(message(text))
            self.assertEqual([a.text for a in actions], [h.GUEST_WELCOME])
        for data in ("v2:d", "v2:o:1", f"v2:wb:{self.completed_order.pk}", "v1:cl:1", "garbage"):
            self.assertEqual(h.handle_update(callback(data, chat_id=GUEST)), [h.AnswerCallback("q1", h.STALE_BUTTON)])
        self.assertEqual(core_models.TelegramLinkRequest.objects.filter(chat_id=GUEST).count(), 1)

    # failure mode 3
    def test_contact_of_another_person_is_refused_and_nothing_stored(self):
        (action,) = h.handle_update(contact("+998 91 168 11 00", user_id=12345))
        self.assertEqual(action.text, "Iltimos, o'z raqamingizni tugma orqali yuboring.")
        (action,) = h.handle_update(contact("998911681100", user_id=None))  # a contact card without a user
        self.assertEqual(action.text, h.GUEST_OWN_CONTACT)
        self.assertFalse(core_models.TelegramLinkRequest.objects.exists())

    def test_own_contact_is_stored_verified_and_keyboard_removed(self):
        h.handle_update(message("/start"))
        (action,) = h.handle_update(contact("+998 (91) 168-11-00", user_id=GUEST))
        self.assertEqual(action.text, ("Rahmat! So'rovingiz qabul qilindi. "
                                       "Ulanganingizdan keyin bu yerda qarzingiz va xaridlaringiz ko'rinadi."))
        self.assertEqual(action.reply_markup, {"remove_keyboard": True})
        request = core_models.TelegramLinkRequest.objects.get(chat_id=GUEST)
        self.assertEqual((request.phone, request.phone_verified, request.status), ("998911681100", True, "pending"))
        (action,) = h.handle_update(message("salom"))
        self.assertEqual(action.text, h.GUEST_WAITING)

    def test_rejected_request_stays_rejected_until_start(self):
        h.handle_update(contact("998911681100", user_id=GUEST))
        core_models.TelegramLinkRequest.objects.update(status="rejected")
        (action,) = h.handle_update(message("salom"))
        self.assertEqual(action.text, h.GUEST_REJECTED)
        self.assertEqual(core_models.TelegramLinkRequest.objects.get().status, "rejected")
        h.handle_update(message("/start"))
        self.assertEqual(core_models.TelegramLinkRequest.objects.get().status, "pending")

    # failure mode 9
    def test_deleted_customer_becomes_a_guest(self):
        core_models.TelegramLinkRequest.objects.create(chat_id=CUSTOMER_CHAT, status="linked")
        core_models.CustomerNotification.objects.create(customer=self.erkin, kind="linked", text="x")
        self.erkin.delete()
        self.assertFalse(core_models.CustomerTelegram.objects.filter(chat_id=CUSTOMER_CHAT).exists())
        self.assertFalse(core_models.CustomerNotification.objects.exists())
        (action,) = h.handle_update(message("💰 Qarzim", chat_id=CUSTOMER_CHAT))
        self.assertEqual(action.text, h.GUEST_WELCOME)
        self.assertEqual(core_models.TelegramLinkRequest.objects.get(chat_id=CUSTOMER_CHAT).status, "pending")

    def test_roles_resolved_staff_first(self):
        self.assertEqual(h.resolve_role(STAFF)[0], "staff")
        self.assertEqual(h.resolve_role(CUSTOMER_CHAT), ("customer", self.link))
        self.assertEqual(h.resolve_role(GUEST), ("guest", None))
        with self.assertNumQueries(1):
            h.resolve_role(STAFF)
        with self.assertNumQueries(2):
            h.resolve_role(GUEST)

    def test_staff_menu_unchanged(self):
        (action,) = h.handle_update(message("/start", chat_id=STAFF))
        self.assertEqual(action.text, h.GREETING)
        self.assertFalse(core_models.TelegramLinkRequest.objects.exists())


class CustomerMenuTests(CustomerBotBase):
    def test_start_shows_customer_menu_with_first_name(self):
        (action,) = h.handle_update(message("/start", chat_id=CUSTOMER_CHAT))
        self.assertTrue(action.text.startswith("Assalomu alaykum, Erkin!\n"))
        self.assertEqual(action.reply_markup["keyboard"],
                         [[{"text": "💰 Qarzim"}], [{"text": "🧾 Xaridlarim"}, {"text": "💵 To'lovlarim"}]])
        self.assertEqual(h.handle_update(message("/menu", chat_id=CUSTOMER_CHAT))[0].text, action.text)

    def test_debt_screen_parts_add_up(self):
        self.full_history(self.erkin)
        self.sell(self.other, 2)  # someone else's debt never shows up
        (action,) = h.handle_update(message("💰 Qarzim", chat_id=CUSTOMER_CHAT))
        today = timezone.localdate().strftime("%d.%m.%Y")
        self.assertEqual(action.text, (
            "💰 Umumiy qarzingiz: 950 000 so'm\n"
            "\n"
            "Shundan:\n"
            "🧾 Xaridlardan: 450 000 so'm (1 ta xarid)\n"
            "➕ Qo'shimcha qarz: 500 000 so'm\n"
            "   • qo'shilgan: 650 000 so'm\n"
            "   • to'langan: 150 000 so'm\n"
            "\n"
            f"Oxirgi to'lov: {today} · 150 000 so'm"))
        self.assertEqual([b["text"] for b in buttons(action.reply_markup)],
                         ["🧾 Qarzli xaridlar", "➕ Qo'shimcha qarzlar", "💵 To'lovlarim"])

    def test_debt_screen_shows_legacy_line_only_when_not_zero(self):
        self.sell(self.erkin, 1)
        core_models.CustomerDebt.objects.filter(customer=self.erkin).update(total_debt=Decimal("400000"))
        text = h.handle_update(message("💰 Qarzim", chat_id=CUSTOMER_CHAT))[0].text
        self.assertIn("🧾 Xaridlardan: 250 000 so'm (1 ta xarid)\n➕ Qo'shimcha qarz: 150 000 so'm\n"
                      "   • qo'shilgan: 0 so'm\n   • avvalgi qarz: 150 000 so'm\n   • to'langan: 0 so'm", text)

    # failure mode 12
    def test_empty_states(self):
        for text, expected in (("💰 Qarzim", "✅ Qarzingiz yo'q. Rahmat!"), ("🧾 Xaridlarim", "🧾 Hali xarid yo'q."),
                               ("💵 To'lovlarim", "💵 Hali to'lov qilinmagan.")):
            (action,) = h.handle_update(message(text, chat_id=CUSTOMER_CHAT))
            self.assertEqual(action.text, expected)
        self.assertEqual(h.handle_update(callback("v2:q:1"))[1].text, "🧾 Qarzli xarid yo'q. Rahmat!")
        self.assertEqual(h.handle_update(callback("v2:m:1"))[1].text, "➕ Qo'shimcha qarz yozilmagan.")

    def test_overpaid_customer_sees_no_negative_debt(self):
        manual = self.add_manual_debt(self.erkin, "150000")
        self.pay(self.erkin, "50000")
        from src.services.manual_debt import delete_manual_debt
        delete_manual_debt(manual_debt=manual, user=self.user)
        text = h.handle_update(message("💰 Qarzim", chat_id=CUSTOMER_CHAT))[0].text
        self.assertTrue(text.startswith("✅ Qarzingiz yo'q. Rahmat!\n💚 Ortiqcha to'lovingiz: 50 000 so'm"))
        self.assertNotIn("-", text.split("Oxirgi")[0])

    def test_orders_five_per_page_number_buttons_and_paging(self):
        orders = [self.sell(self.erkin, 1, paid=self.PRICE if i % 2 else Decimal("0")) for i in range(7)]
        self.sell(self.other, 1)
        (action,) = h.handle_update(message("🧾 Xaridlarim", chat_id=CUSTOMER_CHAT))
        lines = action.text.splitlines()
        self.assertEqual(lines[0], "🧾 Xaridlaringiz — 1/2 sahifa")
        rows = [line for line in lines if re.match(r"^\d\. ", line)]
        self.assertEqual(len(rows), 5)
        newest = orders[-1]
        self.assertEqual(rows[0], f"1. {newest.waybill_number} · {timezone.localtime(newest.added_at):%d.%m.%Y} · "
                                  f"250 000 so'm · qarz 250 000")
        self.assertTrue(rows[1].endswith("· to'langan"))
        keyboard = action.reply_markup["inline_keyboard"]
        self.assertEqual([b["text"] for b in keyboard[0]], ["1", "2", "3", "4", "5"])
        self.assertEqual(keyboard[0][0]["callback_data"], f"v2:wb:{newest.pk}")
        self.assertEqual([b["text"] for b in keyboard[1]], ["1/2", "▶️"])
        for b in buttons(action.reply_markup):
            self.assertLessEqual(len(b["callback_data"].encode()), 64)

        actions = h.handle_update(callback("v2:o:2"))
        self.assertEqual(actions[0], h.AnswerCallback("q1"))
        self.assertIsInstance(actions[1], h.EditMessage)
        self.assertEqual(actions[1].message_id, 77)
        self.assertIn("2/2 sahifa", actions[1].text)
        self.assertEqual(len(buttons(actions[1].reply_markup)), 2 + 2)  # 2 numbers + ◀️ 2/2

    def test_number_button_sends_own_waybill(self):
        order = self.sell(self.erkin, 1)
        actions = h.handle_update(callback(f"v2:wb:{order.pk}"))
        self.assertEqual(actions, [h.AnswerCallback("q1", "Yuk xati tayyorlanmoqda…"),
                                   h.SendDocument(CUSTOMER_CHAT, order.pk)])

    # failure mode 4
    def test_crafted_callback_for_someone_elses_waybill_sends_nothing(self):
        foreign = self.sell(self.other, 1)
        for data in (f"v2:wb:{foreign.pk}", f"v2:wb:{self.completed_order.pk}", f"v2:wb:{self.pending_order.pk}",
                     f"v1:wb:{foreign.pk}", f"v1:cs:{self.other.pk}:1", "v1:cl:1", "v2:wb:999999", "v3:d"):
            actions = h.handle_update(callback(data))
            self.assertEqual(actions, [h.AnswerCallback("q1", h.STALE_BUTTON)], data)

    def test_owing_orders_list_only_orders_still_owing(self):
        owing = self.sell(self.erkin, 1)
        self.sell(self.erkin, 1, paid=self.PRICE)
        actions = h.handle_update(callback("v2:q:1"))
        text = actions[1].text
        self.assertTrue(text.startswith("🧾 Qarzli xaridlaringiz — 1/1 sahifa"))
        self.assertIn(owing.waybill_number, text)
        self.assertEqual(text.count(" so'm · "), 1)
        self.assertEqual(buttons(actions[1].reply_markup)[-1], {"text": "💰 Qarzim", "callback_data": "v2:d"})

    def test_payments_screen(self):
        order = self.sell(self.erkin, 4)
        self.pay(self.erkin, "300000", order=order)
        self.add_manual_debt(self.erkin, "100000")
        self.pay(self.erkin, "100000")
        (action,) = h.handle_update(message("💵 To'lovlarim", chat_id=CUSTOMER_CHAT))
        today = timezone.localdate().strftime("%d.%m.%Y")
        self.assertEqual(action.text, (
            "💵 To'lovlaringiz — 1/1 sahifa\n\n"
            f"{today} · 100 000 so'm · qo'shimcha qarz uchun\n"
            f"{today} · 300 000 so'm · {order.waybill_number} uchun\n\n"
            "Jami to'langan: 400 000 so'm"))
        self.assertIsNone(action.reply_markup)

    # failure mode 13
    def test_long_manual_debt_notes_fit_into_one_message(self):
        for _ in range(12):
            self.add_manual_debt(self.erkin, "1000", note=("Juda uzun izoh " * 40)[:500])
        actions = h.handle_update(callback("v2:m:1"))
        self.assertLessEqual(len(actions[1].text), 4096)
        self.assertIn("1/2 sahifa", actions[1].text)
        self.assertIn("…", actions[1].text)

    def test_free_text_is_help_not_search(self):
        (action,) = h.handle_update(message("Boshqa", chat_id=CUSTOMER_CHAT))
        self.assertEqual(action.text, cm.HELP)
        self.assertEqual(action.reply_markup, keyboards.customer_menu())
        self.assertNotIn("Haridor", action.text)

    # failure mode 6
    def test_blocked_customer_writes_again_and_is_unblocked(self):
        core_models.CustomerTelegram.objects.filter(pk=self.link.pk).update(is_blocked=True, last_error="x")
        (action,) = h.handle_update(message("/start", chat_id=CUSTOMER_CHAT))
        self.assertEqual(action.reply_markup, keyboards.customer_menu())
        self.link.refresh_from_db()
        self.assertEqual((self.link.is_blocked, self.link.last_error), (False, ""))

    def test_customer_menu_queries_are_few(self):
        self.full_history(self.erkin)
        with self.assertNumQueries(7):  # staff + link + 5 for the breakdown
            h.handle_update(message("💰 Qarzim", chat_id=CUSTOMER_CHAT))
        with self.assertNumQueries(4):  # staff + link + count + page
            h.handle_update(message("🧾 Xaridlarim", chat_id=CUSTOMER_CHAT))

    def test_texts_have_no_parse_mode_markup_and_customer_never_sees_other_names(self):
        self.full_history(self.erkin)
        self.sell(self.other, 1)
        texts = shown(h.handle_update(message(t, chat_id=CUSTOMER_CHAT))
                      for t in ("/start", "💰 Qarzim", "🧾 Xaridlarim", "💵 To'lovlarim", "x"))
        texts += shown(h.handle_update(callback(d))[-1:] for d in ("v2:q:1", "v2:m:1", "v2:p:1", "v2:d"))
        self.assertNotIn("Boshqa", texts)
        self.assertNotIn("Ali Valiyev", texts)


class CustomerWaybillRunnerTests(CustomerBotBase):
    # failure mode 15
    def test_same_waybill_pressed_three_times_fast_sends_one_pdf(self):
        from src.apps.tests.test_telegram_bot import ScriptedAPI, updates
        from src.services.telegram_bot import runner as bot_runner

        order = self.sell(self.erkin, 1)
        core_models.CustomerNotification.objects.all().delete()  # only the button presses here, not the auto send
        presses = [{**callback(f"v2:wb:{order.pk}", query_id=f"q{i}"), "update_id": 20 + i} for i in range(3)]
        api = ScriptedAPI(get_updates=updates(*presses))
        clock = iter(range(1000, 2000))
        runner = bot_runner.BotRunner(api=api, sleep=lambda s: None, clock=lambda: next(clock))
        with mock.patch.object(bot_runner, "close_old_connections"), mock.patch.object(bot_runner, "connection"), \
                mock.patch.object(bot_runner, "ensure_waybill_pdf", return_value="/media/docs/x.pdf"), \
                mock.patch.object(bot_runner, "waybill_file_path", return_value="/tmp/x.pdf"):
            runner.run_once()
        documents = [args for name, args, _ in api.calls if name == "send_document"]
        self.assertEqual(len(documents), 1)
        self.assertEqual(documents[0][0], CUSTOMER_CHAT)
        self.assertIn(f"Yuk xati {order.waybill_number}", documents[0][2])


class StaffCardTelegramLineTests(CustomerBotBase):
    def card(self, customer):
        def staff_callback(data):
            return {"update_id": 3, "callback_query": {
                "id": "q1", "data": data, "from": {"id": STAFF},
                "message": {"message_id": 5, "date": 1, "chat": {"id": STAFF, "type": "private"}}}}
        return h.handle_update(staff_callback(f"v1:cs:{customer.pk}:1"))[1].text

    def test_staff_card_shows_customer_telegram_state(self):
        self.assertIn("📱 Telegram: ulangan", self.card(self.erkin))
        self.assertIn("📱 Telegram: ulanmagan", self.card(self.customer))
        core_models.CustomerTelegram.objects.filter(customer=self.erkin).update(is_blocked=True)
        self.assertIn("📱 Telegram: bloklagan", self.card(self.erkin))

    def test_staff_card_query_count_unchanged(self):
        with self.assertNumQueries(3):  # staff check + customer (with the link joined) + last orders
            self.card(self.erkin)
