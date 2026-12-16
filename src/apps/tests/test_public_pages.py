"""Public pages on the public host: status codes, query counts, SEO tags, prices, sitemap, the closed site."""
import json
import re
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone

import src.core.models as core_models
from src.apps.tests.test_public_site_routing import PUBLIC, PUBLIC_HOST_SETTINGS, PublicMediaTestMixin
from src.apps.tests.test_site_models import make_photo

BASE = "https://ekopenchi.uz"
CRM_PATHS = re.compile(r"""(href|src|action)=["'](/home|/settings|/customers|/product|/payments|/document|/reports|"""
                       r"""/admin|/api|/site/|/media/|/logout|/swagger|/docs)""")
JSON_LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def make_work(title="Oq deraza", category="window", published=True, photos=1, price=None, days_ago=0):
    work = core_models.SiteWork.objects.create(
        title=title, category=category, is_published=published, price=price,
        published_at=timezone.now() - timedelta(days=days_ago))
    for index in range(photos):
        make_photo(work, position=index, is_cover=index == 0)
    return work


@override_settings(PUBLIC_SITE_URL=BASE, **PUBLIC_HOST_SETTINGS)
class PublicPagesTests(PublicMediaTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        site = core_models.SiteSettings.get_solo()
        site.phone_1, site.phone_2 = "+998900000000", "+998911112233"
        site.telegram_username = "ekopenchi_usta"
        site.instagram_url = "https://instagram.com/ekopenchi"
        site.address = "Andijon shahri"
        site.working_hours = "Har kuni 8:00–20:00"
        site.services_text = "Plastik deraza o'rnatish\nEshik yasash\nBalkon yopish\nO'lchov olish"
        site.about = "10 yillik tajriba."
        site.save()
        self.site = site

    def get(self, path):
        return self.client.get(path, HTTP_HOST=PUBLIC)

    def html(self, path):
        response = self.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()

    def pages(self, work):
        return ["/", "/ishlar/", "/ishlar/?tur=window", work.get_absolute_url(), "/robots.txt", "/sitemap.xml"]

    def counts(self, work, alone=False):
        for path in self.pages(work):
            with self.assertNumQueries(self.expected_queries(path, alone)):
                self.assertEqual(self.get(path).status_code, 200, path)

    @staticmethod
    def expected_queries(path, alone=False):
        if path.startswith("/ishlar/") and path[8:9].isdigit():
            # settings, work, its photos, related works, their covers; with no related work at all Django skips the
            # (empty) covers query: 4, never more than 5
            return 4 if alone else 5
        if path == "/robots.txt":
            return 1
        if path == "/sitemap.xml":
            return 4  # settings, calculator on?, then the sitemap paginator: count and works
        return 3  # settings, works (with the total in the same query), covers

    # ---- status codes and query counts ----
    def test_query_counts_do_not_grow_with_the_number_of_works(self):
        first = make_work(photos=3)
        self.counts(first, alone=True)
        make_work(title="Ikkinchi ish", days_ago=1)
        self.counts(first)
        for index in range(28):
            make_work(title=f"Ish {index}", category=("window", "door", "balcony", "other")[index % 4], photos=2,
                      days_ago=index + 2)
        self.assertEqual(core_models.SiteWork.objects.count(), 30)
        self.counts(first)
        self.assertEqual(self.html("/ishlar/").count('class="work-card"'), 12)
        self.assertEqual(self.html("/").count('class="work-card"'), 6)

    def test_pagination_12_per_page_and_bad_pages_are_404(self):
        for index in range(13):
            make_work(title=f"Ish {index}", days_ago=index)
        page2 = self.html("/ishlar/?page=2")
        self.assertEqual(page2.count('class="work-card"'), 1)
        self.assertIn("2 / 2", page2)
        self.assertIn(f'<link rel="canonical" href="{BASE}/ishlar/?page=2">', page2)
        for bad in ("/ishlar/?page=3", "/ishlar/?page=0", "/ishlar/?page=abc"):
            self.assertEqual(self.get(bad).status_code, 404, bad)

    def test_hidden_and_photoless_works_are_404_and_not_listed(self):
        hidden = make_work(title="Yashirin ish", published=False)
        empty = make_work(title="Rasmsiz ish", photos=0)
        shown = make_work(title="Ko'rinadigan ish")
        for work in (hidden, empty):
            self.assertEqual(self.get(work.get_absolute_url()).status_code, 404)
        for path in ("/", "/ishlar/", "/sitemap.xml"):
            page = self.html(path)
            self.assertNotIn("Yashirin ish", page)
            self.assertNotIn(hidden.get_absolute_url(), page)
            self.assertNotIn(empty.get_absolute_url(), page)
        self.assertIn(shown.get_absolute_url(), self.html("/sitemap.xml"))
        self.assertEqual(self.get("/ishlar/999999-yoq/").status_code, 404)

    def test_wrong_slug_redirects_301_to_the_right_url(self):
        work = make_work(title="Qo'ng'ir eshik", category="door")
        self.assertEqual(work.slug, "qongir-eshik")
        response = self.get(f"/ishlar/{work.pk}-eski-nom/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], f"/ishlar/{work.pk}-qongir-eshik/")

    def test_category_filter_and_invalid_value_ignored(self):
        make_work(title="Deraza ishi", category="window")
        make_work(title="Eshik ishi", category="door")
        page = self.html("/ishlar/?tur=door")
        self.assertIn("Eshik ishi", page)
        self.assertNotIn("Deraza ishi", page)
        self.assertIn("<h1", page)
        self.assertIn("Eshik: bajarilgan ishlar", page)
        page = self.html("/ishlar/?tur=garaj")
        self.assertIn("Eshik ishi", page)
        self.assertIn("Deraza ishi", page)
        self.assertIn(f'<link rel="canonical" href="{BASE}/ishlar/">', page)

    def test_price_only_with_the_setting_and_a_price(self):
        priced = make_work(title="Narxli", price=Decimal("2500000"))
        make_work(title="Narxsiz")
        pages = ["/", "/ishlar/", priced.get_absolute_url()]
        for path in pages:
            self.assertNotIn("2 500 000", self.html(path))
            self.assertNotIn("so'm", self.html(path))
        self.site.show_work_prices = True
        self.site.save()
        for path in pages:
            page = self.html(path)
            self.assertIn("2 500 000 so'm", page)
            self.assertEqual(page.count("so'm"), 1)

    def test_seo_tags_canonical_og_and_json_ld(self):
        work = make_work(title="Uchta derazali balkon", category="balcony", photos=2)
        work.description = "Oq profil, 3 tavaqa."
        work.save()

        home = self.html("/")
        self.assertIn('<html lang="uz">', home)
        self.assertIn(f'<link rel="canonical" href="{BASE}/">', home)
        self.assertIn('<meta property="og:title"', home)
        self.assertIn(f'<meta property="og:image" content="{BASE}/public-media/works/', home)
        (business,) = [json.loads(block) for block in JSON_LD.findall(home)]
        self.assertEqual(business["@type"], "HomeAndConstructionBusiness")
        self.assertEqual(business["telephone"], "+998900000000")
        self.assertEqual(business["address"]["addressLocality"], "Andijon")
        self.assertEqual(business["address"]["streetAddress"], "Andijon shahri")
        self.assertEqual(business["areaServed"]["name"], "Andijon viloyati")
        self.assertEqual(business["url"], f"{BASE}/")
        self.assertEqual(business["sameAs"], ["https://instagram.com/ekopenchi", "https://t.me/ekopenchi_usta"])
        self.assertEqual(business["openingHours"], "Mo-Su 08:00-20:00")

        detail = self.html(work.get_absolute_url())
        cover = work.photos.get(is_cover=True)
        self.assertIn(f'<link rel="canonical" href="{BASE}{work.get_absolute_url()}">', detail)
        self.assertIn(f'<meta property="og:image" content="{BASE}{cover.image_large.url}">', detail)
        self.assertIn('<meta property="og:type" content="article">', detail)
        self.assertIn("<title>Uchta derazali balkon — balkon | Ekopenchi</title>", detail)
        self.assertIn('<meta name="description" content="Oq profil, 3 tavaqa.">', detail)
        (creative,) = [json.loads(block) for block in JSON_LD.findall(detail)]
        self.assertEqual(creative["@type"], "CreativeWork")
        self.assertEqual(len(creative["image"]), 2)
        self.assertEqual(creative["image"][0]["contentUrl"], f"{BASE}{cover.image_large.url}")
        self.assertEqual(creative["image"][0]["@type"], "ImageObject")

        titles = {self.html(path).split("<title>")[1].split("</title>")[0]
                  for path in ("/", "/ishlar/", "/ishlar/?tur=door", work.get_absolute_url())}
        self.assertEqual(len(titles), 4, "every page has its own <title>")

    def test_json_ld_cannot_break_out_of_the_script_tag(self):
        self.site.company_name = "</script><script>alert(1)</script>"
        self.site.save()
        make_work()
        home = self.html("/")
        (block,) = JSON_LD.findall(home)
        self.assertNotIn("</script>", block)
        self.assertEqual(json.loads(block)["name"], "</script><script>alert(1)</script>")

    def test_one_h1_images_with_size_alt_and_lazy_loading(self):
        work = make_work(photos=3)
        for index in range(5):
            make_work(title=f"Ish {index}", days_ago=index + 1)
        for path in ("/", "/ishlar/", work.get_absolute_url(), "/yoq-sahifa/"):
            response = self.get(path)
            page = response.content.decode()
            self.assertEqual(len(re.findall(r"<h1[\s>]", page)), 1, path)
            images = re.findall(r"<img\b[^>]*>", page)
            self.assertTrue(path == "/yoq-sahifa/" or images, path)
            for index, tag in enumerate(images):
                for attribute in ("width=", "height=", "alt=", 'decoding="async"'):
                    self.assertIn(attribute, tag, f"{path}: {tag}")
                if index == 0:
                    self.assertIn('fetchpriority="high"', tag)
                    self.assertNotIn('loading="lazy"', tag)
                else:
                    self.assertIn('loading="lazy"', tag)

    def test_sitemap_lists_home_list_and_published_works_with_lastmod(self):
        shown = make_work(title="Ko'rinadi")
        make_work(title="Yashirin", published=False)
        sitemap = self.html("/sitemap.xml")
        locations = re.findall(r"<loc>(.*?)</loc>", sitemap)
        self.assertEqual(locations, [f"{BASE}/", f"{BASE}/ishlar/", f"{BASE}{shown.get_absolute_url()}"])
        self.assertIn(f"<lastmod>{shown.updated_at.date().isoformat()}</lastmod>", sitemap)
        robots = self.html("/robots.txt")
        self.assertIn("Allow: /", robots)
        self.assertIn(f"Sitemap: {BASE}/sitemap.xml", robots)

    def test_closed_site_is_503_with_retry_after_everywhere(self):
        work = make_work()
        self.site.is_site_enabled = False
        self.site.save()
        for path in self.pages(work):
            response = self.get(path)
            self.assertEqual(response.status_code, 503, path)
            self.assertEqual(response["Retry-After"], "3600")
            self.assertIn("Sayt vaqtincha yopiq", response.content.decode())
        # the photos themselves stay reachable (shared links, the CRM)
        self.assertEqual(self.get(work.photos.get().image_small.url).status_code, 200)

    def test_no_crm_url_no_form_no_login_in_public_html(self):
        work = make_work(photos=2)
        for path in ("/", "/ishlar/", "/ishlar/?tur=window", work.get_absolute_url(), "/yoq/"):
            page = self.get(path).content.decode()
            self.assertEqual(CRM_PATHS.findall(page), [], path)
            # the only form is the "call me back" one (phase 3), posting to the public /ariza/
            self.assertEqual(page.count("<form"), page.count('<form class="lead-form" method="post" action="/ariza/"'))
            self.assertEqual(page.count("csrfmiddlewaretoken"), page.count("<form"))
            self.assertNotIn("css/app.css", page)
            self.assertIn("css/site.css", page)
            self.assertNotIn(str(work.author_chat_id or "author"), page)

    def test_home_sections_and_contacts(self):
        make_work()
        page = self.html("/")
        for text in ("Bajarilgan ishlar", "Barcha ishlar", "Xizmatlar", "Biz haqimizda", "Aloqa", "Xaritada ochish"
                     if self.site.map_url else "Aloqa", "Qo'ng'iroq qilish", "+998 90 000 00 00", "+998 91 111 22 33",
                     'href="tel:+998900000000"', 'href="https://t.me/ekopenchi_usta"', "Har kuni 8:00–20:00",
                     "10 yillik tajriba."):
            self.assertIn(text, page)
        self.assertEqual(page.count('class="service"'), 4)

    # ---- the redesign: hero, trust numbers, FAQ, theme script, logo, bundles ----

    def test_hero_picture_fallback_order_in_the_html(self):
        page = self.html("/")
        self.assertIn('class="hero-art settle"', page)  # no work: a drawn window, nothing preloaded as an image
        self.assertNotIn('rel="preload" as="image"', page)
        old = make_work(title="Tanlangan ish", days_ago=30)
        new = make_work(title="Yangi ish")
        page = self.html("/")
        hero = re.search(r'<img src="([^"]+)"[^>]*alt="([^"]*)"[^>]*fetchpriority="high"', page)
        self.assertEqual((hero[1], hero[2]), (new.cover.image_medium.url, "Yangi ish"))
        self.assertIn(f'<link rel="preload" as="image" href="{new.cover.image_medium.url}"', page)
        self.assertNotIn("hero-art", page)
        self.site.hero_work = old
        self.site.save()
        page = self.html("/")
        hero = re.search(r'<img src="([^"]+)"[^>]*alt="([^"]*)"[^>]*fetchpriority="high"', page)
        self.assertEqual((hero[1], hero[2]), (old.cover.image_medium.url, "Tanlangan ish"))
        self.assertIn(f'<link rel="preload" as="image" href="{old.cover.image_medium.url}"', page)
        self.assertEqual(page.count('fetchpriority="high"'), 2)  # the preload and the hero image, nothing else

    def test_trust_numbers_only_when_filled(self):
        make_work()
        page = self.html("/")
        self.assertNotIn('id="stats-title"', page)
        self.assertNotIn("data-count", page)
        self.site.projects_count, self.site.years_experience, self.site.warranty_years = 800, 12, 5
        self.site.save()
        page = self.html("/")
        self.assertIn('id="stats-title"', page)
        for number in (800, 12, 5):
            self.assertIn(f'<span data-count="{number}">{number}</span>', page)  # the final number without JS
        self.assertIn("Kafolat 5 yil", page)

    def test_faq_section_and_faqpage_json_ld(self):
        make_work()
        page = self.html("/")
        self.assertNotIn('id="savollar"', page)
        self.assertNotIn("FAQPage", page)
        self.assertNotIn('href="/#savollar"', page)
        self.site.faq_text = ("O'lchov pullikmi? | Yo'q, bepul.\nbuzuq qator\n"
                              "Kafolat bormi? | Ha, <b>5 yil</b> & xizmat.")
        self.site.save()
        page = self.html("/")
        self.assertIn('id="savollar"', page)
        self.assertIn('href="/#savollar"', page)
        self.assertEqual(page.count("<details"), 2)
        self.assertIn("Ha, &lt;b&gt;5 yil&lt;/b&gt; &amp; xizmat.", page)  # escaped in the HTML
        blocks = [json.loads(block) for block in JSON_LD.findall(page)]
        faq = next(block for block in blocks if block["@type"] == "FAQPage")
        self.assertEqual(faq["@context"], "https://schema.org")
        self.assertEqual([(item["@type"], item["name"], item["acceptedAnswer"]["@type"], item["acceptedAnswer"]["text"])
                          for item in faq["mainEntity"]],
                         [("Question", "O'lchov pullikmi?", "Answer", "Yo'q, bepul."),
                          ("Question", "Kafolat bormi?", "Answer", "Ha, <b>5 yil</b> & xizmat.")])
        self.assertTrue(any(block["@type"] == "HomeAndConstructionBusiness" for block in blocks))

    def test_inline_theme_script_is_small_and_never_touches_the_session(self):
        work = make_work()
        for path in ("/", "/ishlar/", work.get_absolute_url(), "/ariza/rahmat/", "/yoq/"):
            response = self.get(path)
            page = response.content.decode()
            head = page.split("</head>", 1)[0]
            inline = re.findall(r"<script>(.*?)</script>", head, re.S)
            self.assertEqual(len(inline), 1, path)
            self.assertLessEqual(len(inline[0].encode()), 300, path)
            self.assertIn("localStorage", inline[0])
            self.assertIn("try{", inline[0])
            self.assertNotRegex(inline[0], r"cookie|session|fetch|XMLHttpRequest")
            self.assertNotIn("sessionid", response.cookies, path)
            self.assertIn('<meta name="color-scheme" content="light dark">', head)
        self.site.is_site_enabled = False
        self.site.save()
        closed = self.get("/").content.decode().split("</head>", 1)[0]
        self.assertLessEqual(len(re.findall(r"<script>(.*?)</script>", closed, re.S)[0].encode()), 300)

    def test_logo_mark_theme_switch_and_skip_link_on_every_page(self):
        work = make_work(photos=2)
        for path in ("/", "/ishlar/", work.get_absolute_url(), "/ariza/rahmat/", "/yoq/"):
            page = self.get(path).content.decode()
            self.assertRegex(page, r'class="logo"[^>]*>\s*<svg', path)
            self.assertNotRegex(page, r"(?i)puzzle|ekopen-logo", path)  # an own mark, not Ekopen's
            self.assertIn('href="#main"', page, path)
            self.assertIn('role="radiogroup"', page, path)
            self.assertEqual(len(re.findall(r'type="radio" name="theme"', page)), 3, path)

    def test_view_transition_names_are_unique_on_a_page(self):
        work = make_work(photos=3)
        for index in range(5):
            make_work(title=f"Ish {index}", days_ago=index + 1)
        for path in ("/", "/ishlar/", work.get_absolute_url()):
            names = re.findall(r"view-transition-name:\s*([\w-]+)", self.html(path))
            self.assertTrue(names, path)
            self.assertEqual(len(names), len(set(names)), f"{path}: {names}")

    def test_action_bar_and_site_bundle_only_on_public_pages(self):
        work = make_work()
        for path in ("/", "/ishlar/", work.get_absolute_url(), "/ariza/rahmat/", "/yoq/"):
            page = self.get(path).content.decode()
            self.assertEqual(page.count("data-action-bar"), 1, path)
            self.assertIn("css/site.css", page)
            self.assertIn("js/site.js", page)
            self.assertNotIn("css/app.css", page)
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create_superuser(username="boss", password="pass12345"))
        for path in ("/home", "/site/settings/", "/site/works/", "/site/calculator/test/"):
            response = self.client.get(path, HTTP_HOST="testserver")
            self.assertEqual(response.status_code, 200, path)
            page = response.content.decode()
            self.assertIn("css/app.css", page, path)
            for public_only in ("css/site.css", "js/site.js", "data-action-bar", "fonts/onest"):
                self.assertNotIn(public_only, page, path)
