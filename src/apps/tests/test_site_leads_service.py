"""src/services/site_leads.py: create_lead() (honeypot, form token, field rules, source rules, duplicates, limits,
the server-side price, deliveries, query budget, no personal data in the logs) and set_status()."""
import time
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

import src.core.models as core_models
from src.services import site_leads

Lead = core_models.SiteLead
Delivery = core_models.SiteLeadDelivery

NAME = "Zebiniso Qo'chqorova"
PHONE = "+998 93 777 66 55"
COMMENT = "Uchinchi qavat, Bobur ko'chasi"
DOOR = {"v": 1, "kind": "door", "width": 1400, "height": 2000, "qty": 2,
        "root": {"t": "split", "dir": "v", "sizes": [700, 700],
                 "items": [{"t": "leaf", "open": "door_left", "fill": "glass"},
                           {"t": "leaf", "open": "door_right", "fill": "glass"}]}}
META = {"ip": "203.0.113.7", "user_agent": "Mozilla/5.0 (Test)"}


def token(age=10):
    """A form token shown `age` seconds ago."""
    with mock.patch("django.core.signing.time.time", return_value=time.time() - age):
        return site_leads.lead_token()


def form(**fields):
    data = {"name": NAME, "phone": PHONE, "comment": COMMENT, "website": "", "t": token()}
    data.update(fields)
    return data


def calc_form(**fields):
    return form(**{"construction": DOOR, "template_name": "Eshik 2 tabaqali", **fields})


def configure_prices(price="1000000"):
    """One active material for doors: 1 000 000 so'm per m² of the item (markup 30 %, rounding 10 000)."""
    core_models.CalcComponent.objects.create(
        name="Eshik", group="other", kinds=["door"], quantity_key="area_m2", price_source="manual",
        manual_price=Decimal(price), is_active=True)


def recipient(chat_id, **fields):
    data = {"name": f"Xodim {chat_id}", "chat_id": chat_id, "receives_site_leads": True}
    data.update(fields)
    return core_models.TelegramRecipient.objects.create(**data)


def published_work(**fields):
    data = {"title": "Oq deraza", "is_published": True}
    data.update(fields)
    return core_models.SiteWork.objects.create(**data)


class CreateLeadHappyPathTests(TestCase):
    def setUp(self):
        configure_prices()
        self.usta = recipient(1001)

    def test_calculator(self):
        result = site_leads.create_lead(source="calculator", data=calc_form(), request_meta=META)
        self.assertTrue(result.ok)
        lead = Lead.objects.get()
        self.assertEqual(result.lead, lead)
        self.assertEqual((lead.source, lead.name, lead.phone, lead.comment),
                         ("calculator", NAME, "+998937776655", COMMENT))
        self.assertEqual(lead.construction, DOOR)
        self.assertEqual(lead.template_name, "Eshik 2 tabaqali")
        self.assertEqual(len(lead.construction_hash), 64)
        # 1.4 × 2.0 m² × 2 pcs × 1 000 000 = 5 600 000, +30 % = 7 280 000
        self.assertEqual(lead.estimate_price, Decimal("7280000"))
        self.assertEqual(lead.status, Lead.Status.NEW)
        self.assertEqual(lead.user_agent, "Mozilla/5.0 (Test)")
        self.assertEqual(lead.ip_hash, site_leads.ip_hash("203.0.113.7"))
        self.assertNotIn("203.0.113.7", lead.ip_hash)
        delivery = Delivery.objects.get()
        self.assertEqual((delivery.lead, delivery.recipient, delivery.status, delivery.attempts),
                         (lead, self.usta, Delivery.STATUS_PENDING, 0))
        self.assertLessEqual(delivery.next_attempt_at, timezone.now())

    def test_contact(self):
        result = site_leads.create_lead(source="contact", data=form(), request_meta=META)
        self.assertTrue(result.ok)
        lead = Lead.objects.get()
        self.assertEqual((lead.source, lead.construction, lead.construction_hash, lead.estimate_price, lead.work),
                         ("contact", None, "", None, None))

    def test_work(self):
        work = published_work()
        result = site_leads.create_lead(source="work", data=form(work_id=str(work.pk)), request_meta=META)
        self.assertTrue(result.ok)
        self.assertEqual(Lead.objects.get().work, work)

    def test_client_price_is_ignored(self):
        data = calc_form(price=1, estimate_price="1", price_text="1 so'm")
        site_leads.create_lead(source="calculator", data=data, request_meta=META)
        self.assertEqual(Lead.objects.get().estimate_price, Decimal("7280000"))

    def test_not_configured_estimate_still_saves(self):
        core_models.CalcComponent.objects.update(manual_price=None, price_source="manual", is_active=False)
        result = site_leads.create_lead(source="calculator", data=calc_form(), request_meta=META)
        self.assertTrue(result.ok)
        self.assertIsNone(Lead.objects.get().estimate_price)


class CreateLeadRefusalTests(TestCase):
    def assertRefused(self, result, field, message=None, status=400):
        self.assertFalse(result.ok)
        self.assertEqual(result.field, field)
        self.assertEqual(result.status, status)
        if message is not None:
            self.assertEqual(result.error, message)
        self.assertFalse(Lead.objects.exists())

    def test_honeypot_answers_ok_and_saves_nothing(self):
        with self.assertLogs("src.services.site_leads", "INFO") as logs:
            result = site_leads.create_lead(source="contact", data=form(website="http://spam"), request_meta=META)
        self.assertTrue(result.ok)
        self.assertIsNone(result.lead)
        self.assertFalse(Lead.objects.exists())
        self.assertEqual(logs.output, ["INFO:src.services.site_leads:Site lead: honeypot"])

    def test_too_fast(self):
        result = site_leads.create_lead(source="contact", data=form(t=token(age=1)), request_meta=META)
        self.assertRefused(result, "t", "Iltimos, formani to'ldirib, qaytadan yuboring.")

    def test_expired_forged_or_missing_token(self):
        for value in (token(age=6 * 3600 + 5), token()[:-2] + "xx", "", None, "lead"):
            result = site_leads.create_lead(source="contact", data=form(t=value), request_meta=META)
            self.assertRefused(result, "t", "Sahifa eskirgan. Sahifani yangilab, qaytadan yuboring.")

    def test_name_errors(self):
        cases = {"": "Ismingizni yozing.", "  ": "Ismingizni yozing.", "A": "Ism 2–60 harfdan iborat bo'lsin.",
                 "x" * 61: "Ism 2–60 harfdan iborat bo'lsin.",
                 "Ali2": "Ismda faqat harflar, bo'sh joy, apostrof (') va chiziqcha (-) bo'lsin.",
                 "<b>Ali</b>": "Ismda faqat harflar, bo'sh joy, apostrof (') va chiziqcha (-) bo'lsin.",
                 "'-": "Ismda faqat harflar, bo'sh joy, apostrof (') va chiziqcha (-) bo'lsin."}
        for value, message in cases.items():
            result = site_leads.create_lead(source="contact", data=form(name=value), request_meta=META)
            self.assertRefused(result, "name", message)

    def test_names_that_pass(self):
        for value in ("Ali", "O'g'iloy Ka'bova", "Анна-Мария", "  Ali   Vali  "):
            self.assertEqual(site_leads.clean_name(value)[1], "", value)
        self.assertEqual(site_leads.clean_name("  Ali   Vali  ")[0], "Ali Vali")

    def test_phone_errors(self):
        result = site_leads.create_lead(source="contact", data=form(phone=""), request_meta=META)
        self.assertRefused(result, "phone", "Telefon raqamingizni yozing.")
        for value in ("12345", "+7 912 345 67 89", "+998 90 123 45 6"):
            result = site_leads.create_lead(source="contact", data=form(phone=value), request_meta=META)
            self.assertRefused(result, "phone",
                               "Telefon raqamini +998901234567 ko'rinishida kiriting (+998 va 9 ta raqam).")

    def test_comment_rules(self):
        result = site_leads.create_lead(source="contact", data=form(comment="x" * 501), request_meta=META)
        self.assertRefused(result, "comment", "Izoh 500 belgidan oshmasin.")
        self.assertEqual(site_leads.clean_comment("  a\x00b\x1b\r\nc​ \t")[0], "ab\nc")

    def test_bad_construction(self):
        bad = dict(DOOR, width=99999)
        result = site_leads.create_lead(source="calculator", data=form(construction=bad), request_meta=META)
        self.assertRefused(result, "construction", "Eni 30–350 sm oralig'ida bo'lsin.")
        result = site_leads.create_lead(source="calculator", data=form(), request_meta=META)
        self.assertRefused(result, "construction")

    def test_unpublished_or_missing_work(self):
        hidden = published_work(is_published=False)
        for value in (str(hidden.pk), "999999", "", "abc", "1" * 20):
            result = site_leads.create_lead(source="work", data=form(work_id=value), request_meta=META)
            self.assertRefused(result, "work_id", "Ish topilmadi.")

    def test_unknown_source(self):
        result = site_leads.create_lead(source="admin", data=form(), request_meta=META)
        self.assertRefused(result, "")


class DuplicateAndLimitTests(TestCase):
    def create(self, source="contact", meta=META, **fields):
        data = calc_form(**fields) if source == "calculator" else form(**fields)
        return site_leads.create_lead(source=source, data=data, request_meta=meta)

    def age_all(self, delta):
        Lead.objects.update(added_at=timezone.now() - delta)

    def test_duplicate_within_30_minutes(self):
        recipient(5)
        first = self.create("calculator")
        again = self.create("calculator", phone="937776655", comment="boshqa izoh")
        self.assertTrue(again.ok)
        self.assertTrue(again.duplicate)
        self.assertEqual(again.lead.pk, first.lead.pk)
        self.assertEqual(Lead.objects.count(), 1)
        self.assertEqual(Delivery.objects.count(), 1)
        other = self.create("calculator", construction=dict(DOOR, qty=3))
        self.assertFalse(other.duplicate)
        self.assertEqual(Lead.objects.count(), 2)

    def test_duplicate_without_construction(self):
        work = published_work()
        self.create("contact")
        self.assertTrue(self.create("contact").duplicate)
        self.assertFalse(self.create("work", work_id=str(work.pk)).duplicate)  # another source
        self.assertTrue(self.create("work", work_id=str(work.pk)).duplicate)
        self.assertEqual(Lead.objects.count(), 2)

    def test_after_30_minutes_is_a_new_lead(self):
        self.create()
        self.age_all(timedelta(minutes=31))
        result = self.create()
        self.assertFalse(result.duplicate)
        self.assertEqual(Lead.objects.count(), 2)

    def test_ip_limit_5_per_hour(self):
        for index in range(5):
            self.assertTrue(self.create(phone=f"90123450{index}").ok)
        result = self.create(phone="901234599")
        self.assertFalse(result.ok)
        self.assertEqual(result.status, 429)
        self.assertTrue(result.error.startswith("Juda ko'p ariza. Iltimos, telefon orqali bog'laning:"))
        self.assertTrue(self.create(phone="901234599", meta={"ip": "198.51.100.1"}).ok)  # another IP
        self.age_all(timedelta(minutes=61))
        self.assertTrue(self.create(phone="901234598").ok)

    def test_phone_limit_3_per_day(self):
        for index in range(3):
            meta = {"ip": f"198.51.100.{index}"}
            self.assertTrue(self.create(meta=meta, comment=str(index), source="contact"
                                        if index == 0 else "work", work_id=str(published_work().pk)).ok)
        result = self.create(meta={"ip": "198.51.100.9"}, source="calculator")
        self.assertEqual((result.ok, result.status), (False, 429))
        self.age_all(timedelta(hours=25))
        self.assertTrue(self.create(meta={"ip": "198.51.100.9"}, source="calculator").ok)

    def test_global_limit_200_per_day(self):
        Lead.objects.bulk_create([Lead(source="contact", name="X", phone=f"+9989000{index:05d}", ip_hash=str(index))
                                  for index in range(200)])
        result = self.create(meta={"ip": "198.51.100.200"})
        self.assertEqual((result.ok, result.status), (False, 429))
        site = core_models.SiteSettings.get_solo()
        site.phone_1 = "+998901234567"
        site.save()
        self.assertEqual(self.create(meta={"ip": "198.51.100.201"}).error,
                         "Juda ko'p ariza. Iltimos, telefon orqali bog'laning: +998 90 123 45 67")


class DeliveriesAndBudgetTests(TestCase):
    def test_only_active_flagged_recipients(self):
        usta, owner = recipient(1), recipient(2)
        recipient(3, receives_site_leads=False)
        recipient(4, is_active=False)
        site_leads.create_lead(source="contact", data=form(), request_meta=META)
        self.assertEqual(set(Delivery.objects.values_list("recipient_id", flat=True)), {usta.pk, owner.pk})

    def test_no_recipients_still_saves(self):
        result = site_leads.create_lead(source="contact", data=form(), request_meta=META)
        self.assertTrue(result.ok)
        self.assertEqual(Lead.objects.count(), 1)
        self.assertEqual(Delivery.objects.count(), 0)

    def test_query_budget(self):
        configure_prices()
        recipient(1)
        recipient(2)
        site = core_models.SiteSettings.get_solo()
        data = calc_form()
        with CaptureQueriesContext(connection) as queries:
            result = site_leads.create_lead(source="calculator", data=data, request_meta=META, site=site)
        self.assertTrue(result.ok)
        real = [q["sql"] for q in queries.captured_queries if "SAVEPOINT" not in q["sql"]]
        # the endpoint adds the settings row: 6 in all
        self.assertLessEqual(len(real), 5, "\n".join(real))  # 4 here: no product prices query

    def test_no_personal_data_in_logs(self):
        with self.assertLogs("src.services.site_leads", "DEBUG") as logs:
            site_leads.create_lead(source="contact", data=form(), request_meta=META)
            site_leads.create_lead(source="contact", data=form(website="x"), request_meta=META)
            for index in range(6):
                site_leads.create_lead(source="contact", data=form(phone=f"90111220{index}"), request_meta=META)
        text = "\n".join(logs.output)
        for secret in (NAME, "Zebiniso", "937776655", "777 66 55", COMMENT, "Bobur", "203.0.113.7", "90111220"):
            self.assertNotIn(secret, text)
        self.assertIn(f"Site lead {Lead.objects.order_by('id').first().pk} created", text)

    def test_new_count_cache_is_cleared_after_commit(self):
        self.assertEqual(site_leads.new_count(), 0)
        with self.captureOnCommitCallbacks(execute=True):
            site_leads.create_lead(source="contact", data=form(), request_meta=META)
        self.assertEqual(site_leads.new_count(), 1)
        with self.assertNumQueries(0):
            site_leads.new_count()


class SetStatusTests(TestCase):
    def test_status_change_marks_sent_messages(self):
        usta, owner, third = recipient(1), recipient(2), recipient(3)
        site_leads.create_lead(source="contact", data=form(), request_meta=META)
        lead = Lead.objects.get()
        Delivery.objects.filter(recipient__in=[usta, owner]).update(status=Delivery.STATUS_SENT, message_id=10)
        self.assertTrue(site_leads.set_status(lead, Lead.Status.CONTACTED, by_name="Usta Bahodir"))
        lead.refresh_from_db()
        self.assertEqual((lead.status, lead.status_changed_by), ("contacted", "Usta Bahodir"))
        self.assertIsNotNone(lead.status_changed_at)
        dirty = dict(Delivery.objects.values_list("recipient_id", "caption_dirty"))
        self.assertEqual(dirty, {usta.pk: True, owner.pk: True, third.pk: False})

    def test_same_status_is_a_no_op(self):
        site_leads.create_lead(source="contact", data=form(), request_meta=META)
        lead = Lead.objects.get()
        self.assertFalse(site_leads.set_status(lead, Lead.Status.NEW, by_name="x"))
        self.assertFalse(site_leads.set_status(lead, "bogus", by_name="x"))
        self.assertTrue(site_leads.set_status(lead, Lead.Status.AGREED, by_name="x"))
        self.assertFalse(site_leads.set_status(lead, Lead.Status.AGREED, by_name="y"))
        lead.refresh_from_db()
        self.assertEqual(lead.status_changed_by, "x")
