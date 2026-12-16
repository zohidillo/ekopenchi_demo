"""Site leads: SiteLead / SiteLeadDelivery constraints, phone normalisation, size_text, calc_test_url and the data
migration that gives the usta (can_post_to_site) the lead flag."""
import base64
import importlib
import json

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

import src.core.models as core_models

Lead = core_models.SiteLead
Delivery = core_models.SiteLeadDelivery
recipients_migration = importlib.import_module("src.core.migrations.0024_site_leads_recipients")

DOOR = {"v": 1, "kind": "door", "width": 1400, "height": 2000, "qty": 2,
        "root": {"t": "split", "dir": "v", "sizes": [700, 700],
                 "items": [{"t": "leaf", "open": "door_left", "fill": "half_panel"},
                           {"t": "leaf", "open": "door_right", "fill": "glass"}]}}


def lead(**fields):
    data = {"source": Lead.Source.CONTACT, "name": "Test Mijoz", "phone": "+998901112233", "ip_hash": "a" * 64}
    data.update(fields)
    return Lead(**data)


def work():
    return core_models.SiteWork.objects.create(title="Oq deraza")


def decode(value):
    return json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))


class SiteLeadConstraintTests(TestCase):
    def test_calculator_needs_a_construction(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            lead(source=Lead.Source.CALCULATOR).save()
        lead(source=Lead.Source.CALCULATOR, construction=DOOR).save()

    def test_other_sources_have_no_construction(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            lead(source=Lead.Source.CONTACT, construction=DOOR).save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            lead(source=Lead.Source.WORK, construction=DOOR).save()

    def test_work_only_with_work_source(self):
        item = work()
        with self.assertRaises(IntegrityError), transaction.atomic():
            lead(source=Lead.Source.CONTACT, work=item).save()
        saved = lead(source=Lead.Source.WORK, work=item)
        saved.save()
        item.delete()
        saved.refresh_from_db()
        self.assertIsNone(saved.work_id)  # SET_NULL: the lead stays

    def test_full_clean_messages_in_uzbek(self):
        item = lead(source=Lead.Source.CONTACT, work=work(), phone="12345", comment="x" * 501)
        with self.assertRaises(ValidationError) as caught:
            item.full_clean()
        errors = caught.exception.message_dict
        self.assertIn("Telefon raqamini +998901234567 ko'rinishida kiriting (+998 va 9 ta raqam).", errors["phone"])
        self.assertIn("Izoh 500 belgidan oshmasin.", errors["comment"])
        self.assertIn("Ish faqat \"Ish sahifasi\" manbali arizaga bog'lanadi.", errors["__all__"])

    def test_one_delivery_per_recipient(self):
        saved = lead()
        saved.save()
        recipient = core_models.TelegramRecipient.objects.create(name="Usta", chat_id=111)
        Delivery.objects.create(lead=saved, recipient=recipient)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Delivery.objects.create(lead=saved, recipient=recipient)
        saved.delete()
        self.assertFalse(Delivery.objects.exists())  # CASCADE with the lead


class SiteLeadMethodsTests(TestCase):
    def test_phone_is_normalised(self):
        for raw in ("+998 90 111-22-33", "998901112233", "90 111 22 33"):
            saved = lead(phone=raw)
            saved.save()
            self.assertEqual(saved.phone, "+998901112233")

    def test_user_agent_is_truncated(self):
        saved = lead(user_agent="x" * 300)
        saved.save()
        self.assertEqual(len(saved.user_agent), 200)

    def test_size_text(self):
        self.assertEqual(lead(source=Lead.Source.CALCULATOR, construction=DOOR).size_text(), "140 × 200 sm, 2 dona")
        odd = dict(DOOR, width=1405, qty=1)
        self.assertEqual(lead(construction=odd).size_text(), "140.5 × 200 sm, 1 dona")
        self.assertEqual(lead().size_text(), "")

    def test_model_label(self):
        self.assertEqual(lead(construction=DOOR).model_label, "Eshik")
        self.assertEqual(lead(construction=DOOR, template_name="Eshik 2 tabaqali").model_label, "Eshik 2 tabaqali")
        self.assertEqual(lead().model_label, "")

    def test_calc_test_url_round_trip(self):
        saved = lead(source=Lead.Source.CALCULATOR, construction=DOOR)
        saved.save()
        saved.refresh_from_db()  # jsonb reorders the keys: the link must still carry the same construction
        url = saved.calc_test_url()
        self.assertTrue(url.startswith("/site/calculator/test/?m="))
        value = url.split("?m=", 1)[1]
        self.assertNotIn("=", value)
        self.assertNotIn("+", value)
        self.assertNotIn("/", value)
        self.assertEqual(decode(value), DOOR)
        self.assertEqual(lead().calc_test_url(), "")

    @override_settings(CRM_SITE_URL="https://crm.example.uz")
    def test_crm_url(self):
        saved = lead()
        saved.save()
        self.assertEqual(saved.crm_url(), f"https://crm.example.uz/site/leads/{saved.pk}/")

    def test_defaults_of_new_settings(self):
        site = core_models.SiteSettings.get_solo()
        self.assertIs(site.leads_enabled, True)
        self.assertEqual(site.lead_success_text,
                         "Rahmat! Arizangiz qabul qilindi. Usta tez orada siz bilan bog'lanadi.")
        self.assertIs(core_models.TelegramRecipient(name="X", chat_id=1).receives_site_leads, False)


class RecipientsMigrationTests(TestCase):
    def test_flags_only_active_site_posters(self):
        Recipient = core_models.TelegramRecipient
        usta = Recipient.objects.create(name="Usta", chat_id=1, can_post_to_site=True)
        owner = Recipient.objects.create(name="Ega", chat_id=2)
        off = Recipient.objects.create(name="Eski usta", chat_id=3, can_post_to_site=True, is_active=False)
        recipients_migration.flag_site_posters(apps, None)
        flags = dict(Recipient.objects.values_list("pk", "receives_site_leads"))
        self.assertEqual(flags, {usta.pk: True, owner.pk: False, off.pk: False})
