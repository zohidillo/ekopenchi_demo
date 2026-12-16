"""CRM "Sayt" section: superuser only (a seller gets 403), works with photos, site settings, the Telegram flag."""
import os
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import override_settings

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase, shown_text
from src.apps.tests.test_public_site_routing import PublicMediaTestMixin
from src.apps.tests.test_site_images import jpeg_with_gps, upload
from src.apps.tests.test_site_models import make_photo

Work = core_models.SiteWork
Photo = core_models.SiteWorkPhoto


def stored_files(root):
    return sorted(os.path.relpath(os.path.join(folder, name), root)
                  for folder, _dirs, names in os.walk(root) for name in names)


class SiteCrmTests(PublicMediaTestMixin, WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.work = Work.objects.create(title="Mavjud ish", category="door")
        self.photo = make_photo(self.work, is_cover=True)
        core_models.SiteSettings.get_solo()  # the row exists, as on a running site: no INSERT inside a measured page

    def work_data(self, **overrides):
        data = {"title": "Oq deraza", "category": "window", "description": "", "price": "",
                "is_published": "on", "published_at": "2026-10-20T10:30"}
        data.update(overrides)
        return data

    # ---- access ----
    def test_seller_gets_403_everywhere_admin_200(self):
        seller = get_user_model().objects.create_user(username="seller", password="pass12345", role="seller")
        get_urls = ["/site/settings/", "/site/works/", "/site/works/create/", f"/site/works/{self.work.pk}/update/"]
        post_urls = get_urls + [f"/site/works/{self.work.pk}/delete/", f"/site/works/{self.work.pk}/toggle/",
                                f"/site/works/photos/{self.photo.pk}/"]
        for url in get_urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.force_login(seller)
        for url in get_urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        for url in post_urls:
            self.assertEqual(self.client.post(url, {"action": "delete", "title": "x"}).status_code, 403, url)
        self.assertTrue(Work.objects.filter(pk=self.work.pk, is_published=True).exists())
        self.assertTrue(Photo.objects.filter(pk=self.photo.pk).exists())
        self.assertNotIn("/site/works/", self.client.get("/home").content.decode())  # no "Sayt" menu

    @override_settings(PUBLIC_SITE_URL="https://ekopenchi.uz")
    def test_sidebar_has_the_sayt_dropdown_for_admin(self):
        page = self.client.get("/site/works/").content.decode()
        self.assertIn('<details id="siteSection" open>', page)
        self.assertIn('href="/site/settings/"', page)
        self.assertIn('<a href="https://ekopenchi.uz/" target="_blank" rel="noopener">', page)
        self.assertIn('<details id="siteSection" >', self.client.get("/home").content.decode())

    def test_post_only_actions_refuse_get(self):
        for url in (f"/site/works/{self.work.pk}/delete/", f"/site/works/{self.work.pk}/toggle/",
                    f"/site/works/photos/{self.photo.pk}/"):
            self.assertEqual(self.client.get(url).status_code, 405, url)

    # ---- create / update ----
    def test_create_work_with_two_images_makes_six_files(self):
        before = stored_files(self.public_media_root)
        response = self.client.post("/site/works/create/", {
            **self.work_data(price="1500000"),
            "photos": [upload(jpeg_with_gps(), "a.jpg"), upload(jpeg_with_gps(600, 400), "b.jpg")],
        })
        work = Work.objects.get(title="Oq deraza")
        self.assertRedirects(response, f"/site/works/{work.pk}/update/", fetch_redirect_response=False)
        self.assertEqual(work.source, "web")
        self.assertEqual(work.created_by, self.user)
        self.assertEqual(work.price, Decimal("1500000"))
        photos = list(work.photos.order_by("position"))
        self.assertEqual([p.is_cover for p in photos], [True, False])
        self.assertEqual(len(stored_files(self.public_media_root)) - len(before), 6)
        self.assertIn("Ish saqlandi: Oq deraza (+2 ta rasm)", shown_text(response))

    def test_create_needs_a_photo_and_bad_files_are_named(self):
        response = self.client.post("/site/works/create/", self.work_data())
        self.assertEqual(response.status_code, 200)
        self.assertIn("Kamida bitta rasm yuklang", shown_text(response))
        response = self.client.post("/site/works/create/", {
            **self.work_data(), "photos": [upload(jpeg_with_gps(), "yaxshi.jpg"), upload(b"matn", "iphone.heic")]})
        self.assertEqual(response.status_code, 200)
        self.assertIn("iphone.heic: Faqat JPG, PNG yoki WebP rasm yuboring.", shown_text(response))
        self.assertFalse(Work.objects.filter(title="Oq deraza").exists())
        self.assertEqual(len(stored_files(self.public_media_root)), 3)  # only the fixture photo

    def test_price_is_optional_and_zero_is_rejected(self):
        work_url = f"/site/works/{self.work.pk}/update/"
        response = self.client.post(work_url, self.work_data(price="0"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("Narx 0 dan katta bo'lsin. Narx bo'lmasa, maydonni bo'sh qoldiring.", shown_text(response))
        response = self.client.post(work_url, self.work_data(price=""))
        self.assertEqual(response.status_code, 302)
        self.work.refresh_from_db()
        self.assertIsNone(self.work.price)
        self.assertEqual(self.work.title, "Oq deraza")
        self.assertEqual(self.work.slug, "oq-deraza")

    def test_update_adds_photos_after_the_existing_ones(self):
        self.client.post(f"/site/works/{self.work.pk}/update/", {**self.work_data(),
                                                                  "photos": [upload(jpeg_with_gps())]})
        photos = list(self.work.photos.order_by("position"))
        self.assertEqual(len(photos), 2)
        self.assertEqual(photos[0].pk, self.photo.pk)
        self.assertTrue(photos[0].is_cover)
        self.assertFalse(photos[1].is_cover)

    # ---- photos ----
    def test_cover_reorder_and_delete_photo(self):
        second, third = make_photo(self.work, position=1), make_photo(self.work, position=2)
        url = "/site/works/photos/{}/"

        response = self.client.post(url.format(third.pk), {"action": "cover"})
        self.assertEqual(response.headers["Location"], f"/site/works/{self.work.pk}/update/#rasmlar")
        self.assertEqual(list(Photo.objects.filter(is_cover=True).values_list("pk", flat=True)), [third.pk])

        self.client.post(url.format(third.pk), {"action": "left"})
        self.assertEqual(list(self.work.photos.order_by("position").values_list("pk", flat=True)),
                         [self.photo.pk, third.pk, second.pk])
        self.client.post(url.format(self.photo.pk), {"action": "left"})  # already first: nothing moves
        self.client.post(url.format(self.photo.pk), {"action": "right"})
        self.assertEqual(list(self.work.photos.order_by("position").values_list("pk", flat=True)),
                         [third.pk, self.photo.pk, second.pk])

        files = [os.path.join(self.public_media_root, name) for name in third.file_names()]
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url.format(third.pk), {"action": "delete"})
        self.assertFalse(Photo.objects.filter(pk=third.pk).exists())
        self.assertFalse(any(os.path.exists(path) for path in files))
        # the deleted photo was the cover: the next one in order takes over
        self.assertEqual(list(Photo.objects.filter(is_cover=True).values_list("pk", flat=True)), [self.photo.pk])

    def test_toggle_and_delete_work_removes_its_files(self):
        response = self.client.post(f"/site/works/{self.work.pk}/toggle/", {"next": "/site/works/?status=hidden"})
        self.assertEqual(response.headers["Location"], "/site/works/?status=hidden")
        self.work.refresh_from_db()
        self.assertFalse(self.work.is_published)
        self.assertIn("Saytdan yashirildi", shown_text(response))
        response = self.client.post(f"/site/works/{self.work.pk}/toggle/", {"next": "https://evil.example/"})
        self.assertEqual(response.headers["Location"], "/site/works/")

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/site/works/{self.work.pk}/delete/")
        self.assertEqual(response.headers["Location"], "/site/works/")
        self.assertIn("Ish o'chirildi: Mavjud ish", shown_text(response))
        self.assertFalse(Work.objects.exists())
        self.assertEqual(stored_files(self.public_media_root), [])

    # ---- list ----
    def test_list_query_count_does_not_grow_filters_and_pagination(self):
        def count_queries():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext

            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get("/site/works/").status_code, 200)
            return len(ctx)

        # Warm the sidebar badge caches before measuring how the list scales.
        self.assertEqual(self.client.get("/site/works/").status_code, 200)
        one = count_queries()
        for index in range(24):
            make_photo(Work.objects.create(title=f"Ish {index}", category="window", is_published=index % 2 == 0),
                       is_cover=True)
        self.assertEqual(count_queries(), one)
        page = self.client.get("/site/works/").content.decode()
        self.assertEqual(page.count('<td><a class="link link-primary font-medium" href="/site/works/'), 20)
        self.assertIn("Jami 25 ta", page)
        self.assertEqual(self.client.get("/site/works/?page=2").content.decode().count(
            '<td><a class="link link-primary font-medium"'), 5)
        door = self.client.get("/site/works/?category=door").content.decode()
        self.assertIn("Mavjud ish", door)
        self.assertNotIn("Ish 1<", door)
        hidden = self.client.get("/site/works/?status=hidden").content.decode()
        self.assertIn("Jami 12 ta", hidden)
        found = self.client.get("/site/works/?q=ish+2").content.decode()
        self.assertIn("Ish 2", found)
        self.assertIn("Ish 23", found)
        self.assertNotIn("Ish 5<", found)

    # ---- settings ----
    def test_site_settings_saved_normalised_and_errors_under_fields(self):
        data = {"company_name": "Ekopenchi", "tagline": "Deraza", "about": "", "services_text": "Deraza\nEshik",
                "phone_1": "90 123 45 67", "phone_2": "", "phone_3": "", "telegram_username": "@usta_ali",
                "instagram_url": "", "address": "Andijon", "map_url": "", "working_hours": "", "seo_title": "",
                "seo_description": "", "is_site_enabled": "on", "show_work_prices": "on"}
        response = self.client.post("/site/settings/", data)
        self.assertEqual(response.headers["Location"], "/site/settings/")
        self.assertIn("Sayt sozlamalari saqlandi", shown_text(response))
        site = core_models.SiteSettings.get_solo()
        self.assertEqual((site.phone_1, site.telegram_username), ("+998901234567", "usta_ali"))
        self.assertTrue(site.show_work_prices)
        self.assertEqual(site.modified_by, self.user)

        response = self.client.post("/site/settings/", {**data, "phone_1": "123", "instagram_url": "https://vk.com/x"})
        self.assertEqual(response.status_code, 200)
        text = shown_text(response)
        self.assertIn("Saqlab bo'lmadi: belgilangan maydonlarni tuzating.", text)
        self.assertIn("+998901234567 ko'rinishida", text)
        self.assertIn("Instagram sahifangiz havolasini kiriting", text)
        for group in ("1. Kompaniya", "2. Aloqa", "3. Ishlar", "4. SEO", "5. Sayt holati"):
            self.assertIn(group, text)
        response = self.client.post("/site/settings/", {**data, "phone_1": ""})
        self.assertIn("Asosiy telefon majburiy", shown_text(response))

    # ---- Sozlamalar -> Telegram ----
    def test_telegram_recipient_can_post_flag(self):
        response = self.client.post("/settings/telegram", {"action": "add_recipient", "name": "Usta",
                                                           "chat_id": "70001", "can_post_to_site": "on"})
        self.assertEqual(response.status_code, 302)
        usta = core_models.TelegramRecipient.objects.get(chat_id=70001)
        self.assertTrue(usta.can_post_to_site)
        page = self.client.get("/settings/telegram").content.decode()
        self.assertIn("Ustaning Telegram ID'sini shu yerga qo'shing va 'Saytga rasm joylay oladi'ni yoqing.", page)
        self.assertIn("Saytga rasm joylay oladi", page)
        self.assertIn('<i class="bi bi-globe2"></i>Sayt</span>', page)

        response = self.client.post("/settings/telegram", {"action": "toggle_site_recipient", "recipient_id": usta.pk})
        usta.refresh_from_db()
        self.assertFalse(usta.can_post_to_site)
        self.assertIn("endi saytga rasm joylay olmaydi", shown_text(response))
