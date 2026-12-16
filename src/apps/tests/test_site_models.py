"""Public site models: SiteSettings (singleton), SiteWork, SiteWorkPhoto and TelegramRecipient.can_post_to_site."""
import os
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase

import src.core.models as core_models
from src.apps.tests.test_public_site_routing import PublicMediaTestMixin

Site = core_models.SiteSettings
Work = core_models.SiteWork
Photo = core_models.SiteWorkPhoto


def make_photo(work, **fields):
    """A photo row with three tiny files in the (temporary) public storage."""
    photo = Photo(work=work, width=10, height=8, **fields)
    for name in ("image_large", "image_medium", "image_small"):
        getattr(photo, name).save(f"{name}.webp", ContentFile(b"RIFF0000WEBP"), save=False)
    photo.save()
    return photo


class SiteSettingsTests(TestCase):
    def test_singleton_and_one_query_per_request(self):
        request = RequestFactory().get("/")
        first = Site.get_solo(request)
        with self.assertNumQueries(0):
            self.assertIs(Site.get_solo(request), first)
        self.assertEqual(first.company_name, "Ekopenchi")
        self.assertFalse(first.show_work_prices)
        self.assertTrue(first.is_site_enabled)
        self.assertEqual(Site.get_solo().pk, first.pk)
        with self.assertNumQueries(1):  # the row exists: one SELECT per new request
            Site.get_solo(RequestFactory().get("/"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Site(company_name="Boshqa").save()  # save() forces singleton_key = 1: a second row is impossible
        self.assertEqual(Site.objects.count(), 1)

    def test_check_constraint_keeps_key_1(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Site.objects.bulk_create([Site(singleton_key=2, phone_1="+998900000000")])

    def test_phone_validation_and_normalisation(self):
        site = Site.get_solo()
        for raw, stored in (("+998 90 123-45-67", "+998901234567"), ("998901234567", "+998901234567"),
                            ("90 123 45 67", "+998901234567"), ("(90) 1234567", "+998901234567")):
            with self.subTest(raw=raw):
                site.phone_1 = raw
                site.full_clean()
                self.assertEqual(site.phone_1, stored)
        for bad in ("12345", "+7 900 123 45 67", "+998 90 123 45 6", "telefon"):
            with self.subTest(bad=bad):
                site.phone_1 = bad
                with self.assertRaises(ValidationError) as caught:
                    site.full_clean()
                self.assertIn("+998901234567 ko'rinishida", " ".join(caught.exception.message_dict["phone_1"]))
        site.phone_1, site.phone_2 = "+998901234567", "91 111 22 33"
        site.save()
        site.refresh_from_db()
        self.assertEqual(site.phone_2, "+998911112233")
        self.assertEqual(site.phones, ["+998901234567", "+998911112233"])

    def test_telegram_instagram_and_map_validation(self):
        site = Site.get_solo()
        site.phone_1 = "+998901234567"
        site.telegram_username = "@ekopenchi_usta"
        site.instagram_url = "https://www.instagram.com/ekopenchi/"
        site.map_url = "https://yandex.uz/maps/-/CDqZ"
        site.full_clean()
        self.assertEqual(site.telegram_username, "ekopenchi_usta")
        self.assertEqual(site.telegram_url, "https://t.me/ekopenchi_usta")
        for field, value in (("telegram_username", "ab"), ("telegram_username", "bad name!"),
                             ("instagram_url", "https://facebook.com/ekopenchi"),
                             ("map_url", "https://example.com/map")):
            with self.subTest(field=field, value=value):
                fresh = Site(phone_1="+998901234567", **{field: value})
                with self.assertRaises(ValidationError) as caught:
                    fresh.full_clean(validate_unique=False, validate_constraints=False)
                self.assertEqual(list(caught.exception.message_dict), [field])

    def test_title_and_description_fallbacks(self):
        site = Site(company_name="Ekopenchi", tagline="Deraza va eshiklar")
        self.assertEqual(site.page_title, "Ekopenchi — Deraza va eshiklar")
        self.assertEqual(site.page_description, "Deraza va eshiklar")
        site.seo_title, site.seo_description = "SEO sarlavha", "SEO tavsif"
        self.assertEqual((site.page_title, site.page_description), ("SEO sarlavha", "SEO tavsif"))
        site.services_text = "Deraza o'rnatish\n\n- Eshik\n  • Balkon  "
        self.assertEqual(site.services, ["Deraza o'rnatish", "Eshik", "Balkon"])


class SiteWorkTests(PublicMediaTestMixin, TestCase):
    def test_slug_drops_uzbek_apostrophes_and_url_has_id(self):
        work = Work.objects.create(title="Qo'ng'iroqli g‘alaba oʻrnatildi ’ ok")
        self.assertEqual(work.slug, "qongiroqli-galaba-ornatildi-ok")
        self.assertEqual(work.get_absolute_url(), f"/ishlar/{work.pk}-qongiroqli-galaba-ornatildi-ok/")
        work.title = "Yangi nom"
        work.save(update_fields=["title"])
        work.refresh_from_db()
        self.assertEqual(work.slug, "yangi-nom")
        self.assertEqual(Work.objects.create(title="'''").slug, "ish")
        self.assertEqual(Work.objects.create(title="  ").title, core_models.DEFAULT_WORK_TITLE)

    def test_public_price_needs_the_setting_and_a_price(self):
        site = Site.get_solo()
        priced = Work.objects.create(title="A", price=Decimal("1500000"))
        free = Work.objects.create(title="B")
        self.assertIsNone(priced.public_price)  # no site attached: never shown
        self.assertIsNone(priced.attach_site(site).public_price)
        site.show_work_prices = True
        self.assertEqual(priced.attach_site(site).public_price, Decimal("1500000"))
        self.assertIsNone(free.attach_site(site).public_price)

    def test_price_must_be_positive(self):
        work = Work(title="A", price=Decimal("0"))
        with self.assertRaises(ValidationError) as caught:
            work.full_clean()
        self.assertIn("0 dan katta", " ".join(caught.exception.message_dict["price"]))

    def test_album_is_unique_per_author(self):
        Work.objects.create(title="A", author_chat_id=1, telegram_media_group_id="g1")
        Work.objects.create(title="B", author_chat_id=2, telegram_media_group_id="g1")
        Work.objects.create(title="C", author_chat_id=1)
        Work.objects.create(title="D", author_chat_id=1)  # single photos: no album id, no constraint
        with self.assertRaises(IntegrityError), transaction.atomic():
            Work.objects.create(title="E", author_chat_id=1, telegram_media_group_id="g1")

    def test_one_cover_per_work_and_unique_telegram_file(self):
        work = Work.objects.create(title="A")
        make_photo(work, is_cover=True, telegram_file_unique_id="u1")
        make_photo(work)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_photo(work, is_cover=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_photo(Work.objects.create(title="B"), telegram_file_unique_id="u1")
        make_photo(Work.objects.create(title="C"), is_cover=True)  # another work has its own cover

    def test_files_removed_on_delete_queryset_delete_and_cascade(self):
        work = Work.objects.create(title="A")
        photos = [make_photo(work, position=i) for i in range(3)]
        paths = [[os.path.join(self.public_media_root, name) for name in p.file_names()] for p in photos]
        self.assertTrue(all(os.path.isfile(path) for group in paths for path in group))
        self.assertTrue(photos[0].image_large.name.startswith("works/"))

        with self.captureOnCommitCallbacks(execute=True):
            photos[0].delete()
        self.assertFalse(any(os.path.exists(path) for path in paths[0]))
        self.assertTrue(all(os.path.isfile(path) for path in paths[1]))

        with self.captureOnCommitCallbacks(execute=True):
            Photo.objects.filter(pk=photos[1].pk).delete()
        self.assertFalse(any(os.path.exists(path) for path in paths[1]))

        with self.captureOnCommitCallbacks(execute=True):
            work.delete()
        self.assertFalse(any(os.path.exists(path) for path in paths[2]))
        self.assertFalse(Photo.objects.exists())

    def test_rolled_back_delete_keeps_files(self):
        photo = make_photo(Work.objects.create(title="A"))
        path = os.path.join(self.public_media_root, photo.image_small.name)
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    photo.delete()
                    raise RuntimeError("rollback")
            except RuntimeError:
                pass
        self.assertTrue(os.path.isfile(path))


class TelegramRecipientFlagTests(TestCase):
    def test_can_post_to_site_is_off_by_default(self):
        recipient = core_models.TelegramRecipient.objects.create(name="Usta", chat_id=7001)
        self.assertFalse(recipient.can_post_to_site)
        field = core_models.TelegramRecipient._meta.get_field("can_post_to_site")
        self.assertEqual(field.verbose_name, "Saytga rasm joylay oladi")
