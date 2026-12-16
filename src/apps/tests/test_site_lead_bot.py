"""Site leads in the bot: the outbox pass (photo or text per flagged recipient, retries, blocked chats, a bot that
was down), the "Bog'landim" / "Kelishildi" / "Bekor" buttons, the caption limit, the empty pass's single query, the
recipients' settings page, and no personal data in the logs."""
import io
import logging
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

import src.core.models as core_models
from src.apps.tests.test_telegram_bot import TOKEN, buttons, callback
from src.services import site_leads
from src.services.telegram_bot import handlers as h
from src.services.telegram_bot import runner as bot_runner
from src.services.telegram_bot import site_lead_notify as notify
from src.services.telegram_bot.api import Result

Lead = core_models.SiteLead
Delivery = core_models.SiteLeadDelivery
USTA, OWNER, SELLER = 7001, 7002, 7003
DOOR = {"v": 1, "kind": "door", "width": 1400, "height": 2000, "qty": 2,
        "root": {"t": "split", "dir": "v", "sizes": [700, 700],
                 "items": [{"t": "leaf", "open": "door_left", "fill": "glass"},
                           {"t": "leaf", "open": "door_right", "fill": "glass"}]}}
NAME, PHONE, COMMENT = "Gulnoza Yo'ldosheva", "+998935554433", "Kechqurun qo'ng'iroq qiling"


class FakeLeadAPI:
    """Stands in for TelegramAPI. results: {method: Result or [Result, ...]} used in turn; ok otherwise."""

    def __init__(self, **results):
        self.token = TOKEN
        self.results = results
        self.calls = []
        self.next_id = 500

    def refresh_token(self):
        return self.token

    def _answer(self, method):
        planned = self.results.get(method)
        if isinstance(planned, list):
            planned = planned.pop(0) if planned else None
        if planned is not None:
            return planned
        self.next_id += 1
        return Result(True, "ok", data={"message_id": self.next_id})

    def __getattr__(self, method):
        if method.startswith("_"):
            raise AttributeError(method)

        def call(*args, **kwargs):
            self.calls.append((method, args))
            return self._answer(method)
        return call

    def named(self, method):
        return [args for name, args in self.calls if name == method]


def fail(kind, retry_after=None):
    return Result(False, kind, "xato", retry_after)


@override_settings(CRM_SITE_URL="https://crm.ekopenchi.uz")
class LeadDeliveryTests(TestCase):
    def setUp(self):
        self.usta = core_models.TelegramRecipient.objects.create(name="Usta Bahodir", chat_id=USTA,
                                                                 receives_site_leads=True)
        self.owner = core_models.TelegramRecipient.objects.create(name="Ega", chat_id=OWNER, receives_site_leads=True)
        core_models.TelegramRecipient.objects.create(name="Sotuvchi", chat_id=SELLER)

    def lead(self, source="calculator", **fields):
        data = {"source": source, "name": NAME, "phone": PHONE, "comment": COMMENT, "ip_hash": "x" * 64,
                "construction": DOOR if source == "calculator" else None,
                "template_name": "Eshik 2 tabaqali" if source == "calculator" else "",
                "estimate_price": Decimal("7280000") if source == "calculator" else None}
        data.update(fields)
        lead = Lead.objects.create(**data)
        for recipient in (self.usta, self.owner):
            Delivery.objects.create(lead=lead, recipient=recipient)
        return lead

    def send(self, api, now=None):
        return notify.send_pending_site_leads(api, now or timezone.now())

    def row(self, lead, recipient):
        return Delivery.objects.get(lead=lead, recipient=recipient)

    # ---- sending ----
    def test_calculator_lead_goes_as_a_photo_with_buttons(self):
        lead = self.lead()
        api = FakeLeadAPI()
        outcome = self.send(api)
        self.assertEqual(outcome.sent, 2)
        photos = api.named("send_photo")
        self.assertEqual(sorted(args[0] for args in photos), [USTA, OWNER])
        chat_id, png, caption, markup = photos[0]
        self.assertEqual(Image.open(io.BytesIO(png)).format, "PNG")
        self.assertEqual(caption, "\n".join([
            f"Saytdan yangi ariza #{lead.pk}", f"Ism: {NAME}", f"Telefon: {PHONE}",
            "Model: Eshik 2 tabaqali, 140 × 200 sm, 2 dona", "Taxminiy narx: 7 280 000 so'm",
            f"Izoh: {COMMENT}", "Manba: Kalkulyator", "Holati: Yangi",
            f"CRM: https://crm.ekopenchi.uz/site/leads/{lead.pk}/"]))
        self.assertEqual([b["text"] for b in buttons(markup)], ["Bog'landim", "Bekor"])
        self.assertEqual([b["callback_data"] for b in buttons(markup)],
                         [f"sl:contacted:{lead.pk}", f"sl:reject:{lead.pk}"])
        for recipient in (self.usta, self.owner):
            row = self.row(lead, recipient)
            self.assertEqual(row.status, Delivery.STATUS_SENT)
            self.assertIsNotNone(row.message_id)
            self.assertIsNotNone(row.sent_at)
        self.assertEqual(api.named("send_message"), [])
        self.assertEqual(self.send(FakeLeadAPI()).sent, 0)  # nothing twice

    def test_contact_lead_is_text_without_photo(self):
        lead = self.lead("contact", comment="")
        api = FakeLeadAPI()
        self.send(api)
        self.assertEqual(api.named("send_photo"), [])
        text = api.named("send_message")[0][1]
        self.assertNotIn("Model:", text)
        self.assertNotIn("narx", text.lower())
        self.assertNotIn("Izoh:", text)
        self.assertIn("Manba: Aloqa", text)
        self.assertIn(f"Saytdan yangi ariza #{lead.pk}", text)

    def test_work_lead_names_the_work(self):
        work = core_models.SiteWork.objects.create(title="Oq eshik")
        self.lead("work", work=work)
        api = FakeLeadAPI()
        self.send(api)
        self.assertIn("Manba: Ish: Oq eshik", api.named("send_message")[0][1])

    def test_price_not_configured(self):
        self.lead(estimate_price=None)
        api = FakeLeadAPI()
        self.send(api)
        self.assertIn("\nNarx aniqlanmagan\n", api.named("send_photo")[0][2])

    def test_drawing_rendered_once_per_lead(self):
        self.lead()
        api = FakeLeadAPI()
        with mock.patch.object(notify, "render_png", wraps=notify.render_png) as render:
            self.send(api)
        self.assertEqual(render.call_count, 1)

    def test_blocked_recipient_others_still_get_it(self):
        lead = self.lead()
        api = FakeLeadAPI(send_photo=[fail("blocked")])
        self.send(api)
        statuses = {r.recipient_id: r.status for r in Delivery.objects.filter(lead=lead)}
        self.assertEqual(sorted(statuses.values()), [Delivery.STATUS_BLOCKED, Delivery.STATUS_SENT])
        blocked = Delivery.objects.get(lead=lead, status=Delivery.STATUS_BLOCKED)
        self.assertEqual(blocked.last_error, "Qabul qiluvchi botni bloklagan")
        blocked.recipient.refresh_from_db()
        self.assertEqual(blocked.recipient.last_error, "Qabul qiluvchi botni bloklagan")

    def test_chat_not_found_counts_as_blocked(self):
        lead = self.lead("contact")
        self.send(FakeLeadAPI(send_message=[fail("chat_not_found")]))
        self.assertEqual(Delivery.objects.filter(lead=lead, status=Delivery.STATUS_BLOCKED).count(), 1)

    def test_bad_request_retries_with_backoff_then_fails(self):
        lead = self.lead("contact")
        Delivery.objects.filter(recipient=self.owner).delete()
        now = timezone.now()
        waits = []
        for attempt in range(1, 6):
            self.send(FakeLeadAPI(send_message=[fail("bad_request")]), now)
            row = self.row(lead, self.usta)
            self.assertEqual(row.attempts, attempt)
            if attempt < 5:
                self.assertEqual(row.status, Delivery.STATUS_PENDING)
                waits.append((row.next_attempt_at - now).total_seconds())
                api = FakeLeadAPI()
                self.send(api, now)  # not due yet: nothing is sent
                self.assertEqual(api.calls, [])
                now = row.next_attempt_at
        self.assertEqual(waits, [5, 10, 20, 40])
        self.assertEqual(self.row(lead, self.usta).status, Delivery.STATUS_FAILED)

    def test_bot_down_for_a_while_then_delivered(self):
        lead = self.lead()
        for _ in range(8):  # offline / Telegram down: the pass stops, the rows stay pending
            api = FakeLeadAPI(send_photo=[fail("network")])
            outcome = self.send(api)
            self.assertEqual(outcome.stopped_by.kind, "network")
            self.assertEqual(len(api.named("send_photo")), 1)
        self.assertEqual(Delivery.objects.filter(lead=lead, status=Delivery.STATUS_PENDING).count(), 2)
        self.send(FakeLeadAPI(send_photo=[fail("server")]))
        outcome = self.send(FakeLeadAPI())
        self.assertEqual(outcome.sent, 2)
        self.assertEqual(Delivery.objects.filter(lead=lead, status=Delivery.STATUS_SENT).count(), 2)

    def test_runner_pauses_after_429(self):
        self.lead("contact")
        api = FakeLeadAPI(send_message=[fail("too_many", retry_after=30)])
        clock = [1000.0]
        runner = bot_runner.BotRunner(api=api, sleep=lambda s: None, clock=lambda: clock[0])
        runner.site_leads()
        self.assertEqual(runner.leads_paused_until, 1030.0)
        self.assertIsNone(runner.site_leads())
        clock[0] = 1031.0
        self.assertEqual(runner.site_leads().sent, 2)

    def test_inactive_or_unflagged_recipient_after_queueing(self):
        lead = self.lead("contact")
        core_models.TelegramRecipient.objects.filter(pk=self.owner.pk).update(receives_site_leads=False)
        self.send(FakeLeadAPI())
        self.assertEqual(self.row(lead, self.owner).status, Delivery.STATUS_FAILED)
        self.assertEqual(self.row(lead, self.usta).status, Delivery.STATUS_SENT)

    def test_one_broken_row_never_stops_the_pass(self):
        self.lead("contact")
        api = FakeLeadAPI()
        sent = []

        def send_message(chat_id, text, markup=None):
            sent.append(chat_id)
            if len(sent) == 1:
                raise RuntimeError("a broken client")
            return Result(True, "ok", data={"message_id": 1})
        api.send_message = send_message
        with self.assertLogs("src.services.telegram_bot.site_lead_notify", "ERROR"):
            outcome = self.send(api)
        self.assertEqual((len(sent), outcome.sent), (2, 1))

    def test_empty_pass_is_one_query(self):
        with self.assertNumQueries(1):
            outcome = self.send(FakeLeadAPI())
        self.assertEqual((outcome.sent, outcome.edited), (0, 0))

    def test_caption_over_1024_cuts_the_comment(self):
        lead = self.lead(comment="uzun izoh " * 200)
        caption = notify.lead_caption(lead)
        self.assertLessEqual(len(caption), 1024)
        self.assertIn("Izoh: uzun izoh", caption)
        self.assertIn("…", caption)
        self.assertTrue(caption.endswith(f"CRM: https://crm.ekopenchi.uz/site/leads/{lead.pk}/"))
        text = notify.lead_caption(lead, notify.MESSAGE_MAX)
        self.assertGreater(len(text), 1024)

    def test_no_personal_data_in_logs(self):
        self.lead()
        with self.assertLogs("src.services.telegram_bot.site_lead_notify", "INFO") as logs:
            self.send(FakeLeadAPI(send_photo=[fail("bad_request"), fail("blocked")]))
            logging.getLogger("src.services.telegram_bot.site_lead_notify").info("end")
        text = "\n".join(logs.output)
        for secret in (NAME, "Gulnoza", PHONE, "935554433", COMMENT, "Kechqurun", str(USTA), str(OWNER)):
            self.assertNotIn(secret, text)


@override_settings(CRM_SITE_URL="https://crm.ekopenchi.uz")
class LeadButtonTests(TestCase):
    def setUp(self):
        self.usta = core_models.TelegramRecipient.objects.create(name="Usta Bahodir", chat_id=USTA,
                                                                 receives_site_leads=True)
        self.owner = core_models.TelegramRecipient.objects.create(name="Ega", chat_id=OWNER, receives_site_leads=True)
        self.seller = core_models.TelegramRecipient.objects.create(name="Sotuvchi", chat_id=SELLER)
        self.lead = Lead.objects.create(source="calculator", name=NAME, phone=PHONE, ip_hash="x" * 64,
                                        construction=DOOR, estimate_price=Decimal("7280000"))
        for recipient in (self.usta, self.owner):
            Delivery.objects.create(lead=self.lead, recipient=recipient)
        self.api = FakeLeadAPI()
        notify.send_pending_site_leads(self.api, timezone.now())
        self.runner = bot_runner.BotRunner(api=self.api, sleep=lambda s: None)

    def press(self, data, chat_id=USTA, photo=True):
        update = callback(data, chat_id=chat_id, message_id=self.message_id(chat_id))
        if photo:
            update["callback_query"]["message"]["photo"] = [{"file_id": "x", "file_unique_id": "y"}]
        self.api.calls.clear()
        self.runner.process(update)
        return self.api.calls

    def message_id(self, chat_id):
        row = Delivery.objects.filter(lead=self.lead, recipient__chat_id=chat_id).first()
        return row.message_id if row else 77

    def answer(self):
        return [args for name, args in self.api.calls if name == "answer_callback_query"][0][1]

    def test_contacted_edits_this_message_now_and_the_other_on_the_next_pass(self):
        calls = self.press(f"sl:contacted:{self.lead.pk}")
        self.lead.refresh_from_db()
        self.assertEqual((self.lead.status, self.lead.status_changed_by), ("contacted", "Usta Bahodir"))
        self.assertEqual(self.answer(), "Belgilandi: Bog'lanildi")
        edits = [args for name, args in calls if name == "edit_message_caption"]
        self.assertEqual(len(edits), 1)
        chat_id, message_id, caption, markup = edits[0]
        self.assertEqual((chat_id, message_id), (USTA, self.message_id(USTA)))
        self.assertIn("Holati: Bog'lanildi — Usta Bahodir, ", caption)
        self.assertEqual([b["text"] for b in buttons(markup)], ["Kelishildi", "Bekor"])
        self.assertFalse(Delivery.objects.get(lead=self.lead, recipient=self.usta).caption_dirty)
        self.assertTrue(Delivery.objects.get(lead=self.lead, recipient=self.owner).caption_dirty)
        api = FakeLeadAPI()
        outcome = notify.send_pending_site_leads(api, timezone.now())
        self.assertEqual(outcome.edited, 1)
        (chat_id, message_id, caption, markup), = api.named("edit_message_caption")
        self.assertEqual(chat_id, OWNER)
        self.assertIn("Holati: Bog'lanildi", caption)
        self.assertEqual([b["text"] for b in buttons(markup)], ["Kelishildi", "Bekor"])
        self.assertFalse(Delivery.objects.filter(caption_dirty=True).exists())

    def test_agreed_removes_the_buttons(self):
        self.press(f"sl:contacted:{self.lead.pk}")
        calls = self.press(f"sl:agreed:{self.lead.pk}", chat_id=OWNER)
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "agreed")
        (_chat, _mid, caption, markup), = [args for name, args in calls if name == "edit_message_caption"]
        self.assertIsNone(markup)
        self.assertIn("Holati: Kelishildi — Ega", caption)

    def test_reject_asks_first(self):
        calls = self.press(f"sl:reject:{self.lead.pk}")
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "new")
        (_chat, _mid, text, markup), = [args for name, args in calls if name == "edit_message_caption"]
        self.assertEqual(text, f"Ariza #{self.lead.pk} bekor qilinsinmi?")
        self.assertEqual([b["callback_data"] for b in buttons(markup)],
                         [f"sl:rejected:{self.lead.pk}", f"sl:no:{self.lead.pk}"])
        calls = self.press(f"sl:no:{self.lead.pk}")
        (_chat, _mid, text, markup), = [args for name, args in calls if name == "edit_message_caption"]
        self.assertIn("Holati: Yangi", text)
        self.assertEqual([b["text"] for b in buttons(markup)], ["Bog'landim", "Bekor"])
        self.press(f"sl:rejected:{self.lead.pk}")
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "rejected")
        self.assertEqual(self.answer(), "Belgilandi: Bekor qilindi")

    def test_old_button_never_moves_back(self):
        self.press(f"sl:contacted:{self.lead.pk}")
        self.press(f"sl:agreed:{self.lead.pk}")
        self.press(f"sl:contacted:{self.lead.pk}", chat_id=OWNER)
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "agreed")
        self.assertEqual(self.answer(), "Holati allaqachon: Kelishildi")

    def test_text_lead_is_edited_as_text(self):
        self.lead.source, self.lead.construction = "contact", None
        self.lead.save()
        calls = self.press(f"sl:contacted:{self.lead.pk}", photo=False)
        self.assertEqual(len([1 for name, _ in calls if name == "edit_message_text"]), 1)
        self.assertEqual([1 for name, _ in calls if name == "edit_message_caption"], [])

    def test_refused_for_unflagged_forged_and_unknown(self):
        self.press(f"sl:contacted:{self.lead.pk}", chat_id=SELLER)
        self.assertEqual(self.answer(), "Ruxsat yo'q.")
        for data in ("sl:contacted:abc", "sl:delete:1", f"sl:contacted:{self.lead.pk}:1", "sl:", "sl:agreed:" + "9" * 13):
            self.press(data)
            self.assertEqual(self.answer(), h.STALE_BUTTON, data)
        self.press("sl:contacted:999999")
        self.assertEqual(self.answer(), h.STALE_BUTTON)
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "new")
        guest = callback(f"sl:contacted:{self.lead.pk}", chat_id=9999)
        self.assertEqual(h.handle_update(guest), [h.AnswerCallback("q1", h.STALE_BUTTON)])

    def test_inactive_recipient_is_a_guest(self):
        core_models.TelegramRecipient.objects.filter(pk=self.usta.pk).update(is_active=False)
        self.press(f"sl:contacted:{self.lead.pk}")
        self.assertEqual(self.answer(), h.STALE_BUTTON)


class RecipientSettingsTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model

        self.admin = get_user_model().objects.create_superuser("admin_leads", password="x" * 12)
        self.client.force_login(self.admin)

    def test_add_with_flag_badge_and_toggle(self):
        response = self.client.post("/settings/telegram", {"action": "add_recipient", "name": "Usta", "chat_id": "8001",
                                                           "receives_site_leads": "on"})
        self.assertEqual(response.status_code, 302)
        recipient = core_models.TelegramRecipient.objects.get(chat_id=8001)
        self.assertTrue(recipient.receives_site_leads)
        page = self.client.get("/settings/telegram").content.decode()
        self.assertIn("Arizalar</span>", page)
        self.assertIn("Ariza kimga borsin — ustaga va o'zingizga belgilang.", page)
        self.assertIn('name="receives_site_leads"', page)
        self.client.post("/settings/telegram", {"action": "toggle_leads_recipient", "recipient_id": recipient.pk})
        recipient.refresh_from_db()
        self.assertFalse(recipient.receives_site_leads)
