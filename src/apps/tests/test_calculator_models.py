"""Calculator configuration: the calc_* settings, CalcComponent and CalcTemplate (constraints and clean() messages)
and the default data migration (idempotent, every default template valid)."""
import importlib
from decimal import Decimal

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

import src.core.models as core_models
from src.services.calculator import schema

Component = core_models.CalcComponent
Template = core_models.CalcTemplate
defaults_migration = importlib.import_module("src.core.migrations.0022_calculator_defaults")


def make_product(name="Rom profili"):
    return core_models.Product.objects.create(name=name)


def component(**fields):
    data = {"name": "Oyna", "group": "glass", "kinds": ["window"], "quantity_key": "glass_area_m2",
            "price_source": "manual", "manual_price": Decimal("150000"), "is_active": True}
    data.update(fields)
    return Component(**data)


class CalcSettingsTests(TestCase):
    def test_defaults(self):
        site = core_models.SiteSettings.get_solo()
        self.assertIs(site.calc_enabled, False)
        self.assertEqual(site.calc_markup_percent, Decimal("30"))
        self.assertEqual(site.calc_round_to, 10000)
        self.assertEqual(site.calc_note, "Narx taxminiy. Olib borish va o'rnatish narxi kirmaydi. "
                                         "Aniq narx uchun qo'ng'iroq qiling:")
        self.assertEqual((site.calc_min_side_mm, site.calc_max_width_mm, site.calc_max_height_mm,
                          site.calc_min_leaf_mm, site.calc_glass_inset_mm), (300, 3500, 2800, 300, 50))

    def test_min_side_must_be_below_max(self):
        site = core_models.SiteSettings.get_solo()
        site.phone_1 = "+998901234567"
        site.calc_min_side_mm = 3500
        with self.assertRaises(ValidationError) as caught:
            site.full_clean()
        self.assertIn("Eng kichik tomon eng katta en va bo'ydan kichik bo'lsin.", caught.exception.messages)
        with self.assertRaises(IntegrityError), transaction.atomic():
            core_models.SiteSettings.objects.filter(pk=site.pk).update(calc_min_side_mm=2800)
        with self.assertRaises(IntegrityError), transaction.atomic():
            core_models.SiteSettings.objects.filter(pk=site.pk).update(calc_round_to=0)

    def test_markup_and_phone_validation(self):
        site = core_models.SiteSettings.get_solo()
        site.phone_1 = "+998901234567"
        site.calc_markup_percent = Decimal("301")
        site.calc_phone = "12345"
        with self.assertRaises(ValidationError) as caught:
            site.full_clean()
        errors = caught.exception.message_dict
        self.assertEqual(errors["calc_markup_percent"], ["Ustama 300 foizdan oshmasin."])
        self.assertEqual(errors["calc_phone"], [core_models.PHONE_ERROR])

    def test_calc_phone_normalised_and_falls_back_to_site_phones(self):
        site = core_models.SiteSettings.get_solo()
        site.phone_1, site.phone_2 = "+998901234567", "+998911112233"
        site.save()
        self.assertEqual(site.calc_phones, ["+998901234567", "+998911112233"])
        site.calc_phone = "93 555 66 77"
        site.save()
        self.assertEqual(site.calc_phone, "+998935556677")
        self.assertEqual(site.calc_phones, ["+998935556677"])


class CalcComponentTests(TestCase):
    def assertIntegrity(self, **fields):
        with self.assertRaises(IntegrityError), transaction.atomic():
            component(**fields).save()

    def test_active_line_needs_its_price_inactive_does_not(self):
        before = Component.objects.count()
        self.assertIntegrity(price_source="product", product=None)
        self.assertIntegrity(price_source="manual", manual_price=None)
        self.assertIntegrity(price_source="manual", manual_price=Decimal("0"))
        component(is_active=False, manual_price=None).save()
        component(is_active=False, price_source="product", product=None).save()
        component(price_source="product", product=make_product(), manual_price=None).save()
        self.assertEqual(Component.objects.count(), before + 3)

    def test_unit_length_factor_waste_and_kinds_constraints(self):
        self.assertIntegrity(quantity_key="frame_length_m", unit_length_m=Decimal("0"))
        self.assertIntegrity(factor=Decimal("0"))
        self.assertIntegrity(waste_percent=Decimal("100.5"))
        self.assertIntegrity(waste_percent=Decimal("-1"))
        self.assertIntegrity(kinds=[])

    def errors_of(self, instance):
        with self.assertRaises(ValidationError) as caught:
            instance.full_clean()
        return caught.exception.message_dict

    def test_clean_messages(self):
        errors = self.errors_of(component(price_source="product", product=None))
        self.assertEqual(errors["product"], ["Narx CRM mahsulotidan olinsa, mahsulotni tanlang."])
        errors = self.errors_of(component(manual_price=None))
        self.assertEqual(errors["manual_price"], ["Qo'lda narx tanlangan: 0 dan katta narx kiriting."])
        errors = self.errors_of(component(quantity_key="turn_sash_count", unit_length_m=Decimal("6")))
        self.assertEqual(errors["unit_length_m"], [
            "Dona uzunligi faqat metrda o'lchanadigan miqdorlarga (nomi \"m\" bilan tugaydi) qo'yiladi."])
        errors = self.errors_of(component(kinds=[]))
        self.assertEqual(errors["kinds"], ["Kamida bitta turni tanlang (deraza, eshik yoki balkon bloki)."])
        errors = self.errors_of(component(factor=Decimal("0"), waste_percent=Decimal("101")))
        self.assertEqual(errors["factor"], ["Koeffitsiyent 0 dan katta bo'lsin (masalan 1 yoki 2)."])
        self.assertEqual(errors["waste_percent"], ["Chiqindi foizi 0–100 oralig'ida bo'lsin."])
        component(quantity_key="frame_length_m", unit_length_m=Decimal("6")).full_clean()
        component(is_active=False, manual_price=None).full_clean()

    def test_product_cannot_be_deleted_while_used(self):
        product = make_product()
        component(price_source="product", product=product).save()
        with self.assertRaises(Exception), transaction.atomic():
            product.delete()


class CalcTemplateTests(TestCase):
    def structure(self, **overrides):
        data = {"v": 1, "kind": "window", "width": 700, "height": 1200, "qty": 1,
                "root": {"t": "leaf", "open": "fixed", "fill": "glass"}}
        data.update(overrides)
        return data

    def test_unique_name_per_kind(self):
        Template.objects.create(name="Bir xil", kind="window", structure=self.structure())
        Template.objects.create(name="Bir xil", kind="door", structure=self.structure(kind="door"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Template.objects.create(name="Bir xil", kind="window", structure=self.structure())

    def test_clean_validates_the_structure_with_schema(self):
        bad = Template(name="Xato", kind="window", structure=self.structure(width=100))
        with self.assertRaises(ValidationError) as caught:
            bad.full_clean()
        self.assertEqual(caught.exception.message_dict["structure"],
                         ["Chizmada xato: Eni 30–350 sm oralig'ida bo'lsin."])
        door_in_window = Template(name="Eshik", kind="window", structure=self.structure(
            root={"t": "leaf", "open": "door_left", "fill": "glass"}))
        with self.assertRaises(ValidationError) as caught:
            door_in_window.full_clean()
        self.assertEqual(caught.exception.message_dict["structure"],
                         ["Chizmada xato: Eshik tabaqasi faqat eshik yoki balkon blokida bo'ladi."])
        mismatch = Template(name="Tur", kind="door", structure=self.structure())
        with self.assertRaises(ValidationError) as caught:
            mismatch.full_clean()
        self.assertEqual(caught.exception.message_dict["structure"],
                         ["Model turi chizmadagi tur bilan bir xil bo'lsin."])
        Template(name="To'g'ri", kind="window", structure=self.structure()).full_clean()


class DefaultDataMigrationTests(TestCase):
    def test_defaults_exist_inactive_and_valid(self):
        self.assertEqual(Template.objects.count(), 8)
        self.assertEqual(Component.objects.count(), 13)
        self.assertFalse(Component.objects.filter(is_active=True).exists())
        self.assertFalse(Component.objects.filter(manual_price__isnull=False).exists())
        frame = Component.objects.get(name="Rom profili")
        self.assertEqual((frame.quantity_key, frame.unit_length_m, frame.kinds),
                         ("frame_length_m", Decimal("6.00"), ["window", "door", "balcony"]))
        self.assertEqual(set(Template.objects.values_list("kind", flat=True)), {"balcony", "door", "window"})
        for template in Template.objects.all():
            construction = schema.validate(template.structure)
            self.assertEqual(construction.kind, template.kind, template.name)
            template.full_clean()

    def test_running_twice_creates_nothing(self):
        before = (Template.objects.count(), Component.objects.count())
        defaults_migration.create_defaults(apps, None)
        defaults_migration.create_defaults(apps, None)
        self.assertEqual((Template.objects.count(), Component.objects.count()), before)

    def test_fills_only_empty_tables(self):
        Template.objects.all().delete()
        Component.objects.all().delete()
        defaults_migration.create_defaults(apps, None)
        self.assertEqual((Template.objects.count(), Component.objects.count()), (8, 13))
        Template.objects.exclude(name="Eshik 1 tabaqali").delete()
        defaults_migration.create_defaults(apps, None)
        self.assertEqual(Template.objects.count(), 1)  # the admin's choice is kept
