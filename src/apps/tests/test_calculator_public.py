"""Public calculator (/kalkulyator/ on the public host): the page, its navigation and SEO, and the price endpoint
(strict input, CSRF, rate limit, 404 while switched off, and answers that never carry more than the final price)."""
import json
from decimal import Decimal

from django.core.cache import cache
from django.test import Client, TestCase, override_settings

import src.core.models as core_models
from src.apps.public import calculator
from src.apps.tests.test_calculator_estimator import ALL_KINDS, line, product_with_price
from src.apps.tests.test_public_site_routing import PUBLIC, PUBLIC_HOST_SETTINGS

BASE = "https://ekopenchi.uz"
DOOR = {"v": 1, "kind": "door", "width": 900, "height": 1900, "qty": 1,
        "root": {"t": "split", "dir": "v", "sizes": [450, 450], "items": [
            {"t": "leaf", "open": "door_left", "fill": "glass"}, {"t": "leaf", "open": "door_right", "fill": "glass"}]}}
OK_KEYS = {"ok", "price", "price_text", "note", "phones"}
NOT_CONFIGURED_KEYS = {"ok", "reason", "note", "phones"}
ERROR_KEYS = {"ok", "error", "path"}


@override_settings(PUBLIC_SITE_URL=BASE, **PUBLIC_HOST_SETTINGS)
class CalculatorPublicTests(TestCase):
    def setUp(self):
        cache.clear()
        self.site = core_models.SiteSettings.get_solo()
        self.site.phone_1, self.site.phone_2 = "+998900000000", "+998911112233"
        self.site.telegram_username = "ekopenchi_usta"
        self.site.calc_enabled = True
        self.site.save()
        frame = product_with_price("Rom profili", "210000")
        line("Rom profili", "frame_length_m", product=frame, unit_length="6", group="profile")
        line("Eshik furniturasi", "door_leaf_count", price="450000", kinds=["door", "balcony"], group="fittings")

    def post(self, data, client=None, raw=None, **extra):
        body = raw if raw is not None else json.dumps(data)
        return (client or self.client).post("/kalkulyator/narx/", body, content_type="application/json",
                                            HTTP_HOST=PUBLIC, **extra)

    # ---- the page ----
    def test_page_404_while_switched_off(self):
        self.site.calc_enabled = False
        self.site.save()
        self.assertEqual(self.client.get("/kalkulyator/", HTTP_HOST=PUBLIC).status_code, 404)
        self.assertEqual(self.post(DOOR).status_code, 404)
        home = self.client.get("/", HTTP_HOST=PUBLIC).content.decode()
        self.assertNotIn('href="/kalkulyator/"', home)
        self.assertNotIn("/kalkulyator/", self.client.get("/sitemap.xml", HTTP_HOST=PUBLIC).content.decode())

    def test_page_seo_config_and_queries(self):
        with self.assertNumQueries(2):  # settings, active templates
            response = self.client.get("/kalkulyator/", HTTP_HOST=PUBLIC)
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", response.cookies)  # ensure_csrf_cookie: the price request needs it
        page = response.content.decode()
        self.assertIn("<title>Plastik deraza va eshik narxini hisoblash — Andijon | Ekopenchi</title>", page)
        self.assertIn('<link rel="canonical" href="https://ekopenchi.uz/kalkulyator/">', page)
        self.assertIn('<meta name="description" content="Deraza, eshik yoki balkon blokini tanlang', page)
        self.assertEqual(page.count("<h1"), 1)
        self.assertRegex(page, r'<h2 id="calc-how"[^>]*>Narx qanday hisoblanadi</h2>')  # the heading, whatever its style
        self.assertIn("Kalkulyator ishlashi uchun JavaScript kerak. Narxni bilish uchun qo'ng'iroq qiling:", page)
        self.assertIn("data-call-bar", self.client.get("/", HTTP_HOST=PUBLIC).content.decode())
        self.assertNotIn("data-call-bar", page)  # the price bar has the call buttons here
        config = response.context["calc_config"]
        self.assertEqual(set(config), {"mode", "endpoint", "limits", "labels", "templates", "note", "phones",
                                       "telegram", "lead"})
        self.assertEqual(set(config["lead"]), {"endpoint", "t"})  # the "call me back" dialog: no lead data
        self.assertEqual(config["limits"], {"min_side": 300, "max_width": 3500, "max_height": 2800, "min_leaf": 300})
        self.assertEqual(len(config["templates"]), 8)
        self.assertEqual(set(config["templates"][0]), {"id", "name", "kind", "structure"})
        self.assertIn('<script id="calc-config" type="application/json">', page)
        for secret in ("210000", "450000", "Rom profili", "markup", "manual_price"):
            self.assertNotIn(secret, page)

    def test_navigation_hero_and_sitemap_when_on(self):
        home = self.client.get("/", HTTP_HOST=PUBLIC).content.decode()
        self.assertIn('<a href="/kalkulyator/">Narx hisoblash</a>', home)
        self.assertIn("Narxini hisoblang", home)
        self.assertIn(f"<loc>{BASE}/kalkulyator/</loc>", self.client.get("/sitemap.xml", HTTP_HOST=PUBLIC).content.decode())

    def test_crm_host_has_no_calculator(self):
        self.assertNotEqual(self.client.get("/kalkulyator/").status_code, 200)
        self.assertNotEqual(self.client.post("/kalkulyator/narx/", "{}", content_type="application/json").status_code, 200)

    # ---- the endpoint ----
    def test_price_answer_has_only_the_final_price(self):
        response = self.post(DOOR)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), OK_KEYS)
        # frame 5.6 m -> 1 bar 210 000 + 2 door leaves × 450 000 = 1 110 000; +30 % = 1 443 000 -> 1 450 000
        self.assertEqual((data["price"], data["price_text"]), (1450000, "1 450 000 so'm"))
        self.assertEqual(data["phones"], ["+998900000000", "+998911112233"])
        self.assertEqual(data["note"], self.site.calc_note)
        for secret in (b"Rom profili", b"210000", b"450000.00", b"markup", b"lines", b"subtotal", b"cost"):
            self.assertNotIn(secret, response.content)
        self.site.calc_phone = "+998935556677"
        self.site.save()
        self.assertEqual(self.post(DOOR).json()["phones"], ["+998935556677"])

    def test_not_configured_answer(self):
        line("Porog", "door_leaf_count", product=product_with_price("Porog", "0"), kinds=ALL_KINDS)  # no sale price
        response = self.post(DOOR)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": False, "reason": "not_configured", "note": self.site.calc_note,
                                           "phones": ["+998900000000", "+998911112233"]})
        self.assertEqual(set(response.json()), NOT_CONFIGURED_KEYS)

    def test_validation_errors_are_400_with_uzbek_message_and_path(self):
        bad = json.loads(json.dumps(DOOR))
        bad["root"]["sizes"] = [400, 450]
        response = self.post(bad)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"ok": False, "error": "Qismlar eni yig'indisi 90 sm bo'lishi kerak (hozir 85 sm).",
                                           "path": "root.sizes"})
        self.assertEqual(set(response.json()), ERROR_KEYS)
        self.assertEqual(self.post(dict(DOOR, price=1)).json()["error"], "Noma'lum maydon: price.")
        self.assertEqual(self.post(dict(DOOR, width=4000)).json()["error"], "Eni 30–350 sm oralig'ida bo'lsin.")
        self.site.calc_max_width_mm = 800
        self.site.save()
        self.assertEqual(self.post(DOOR).json()["error"], "Eni 30–80 sm oralig'ida bo'lsin.")
        for raw in ("not json", "[1, 2]", "null", "[" * 3000 + "]" * 3000):
            response = self.post(None, raw=raw)
            self.assertEqual(response.status_code, 400 if len(raw) <= 8192 else 413, raw[:10])
            self.assertTrue(set(response.json()) <= ERROR_KEYS)

    def test_body_over_8_kb_is_413(self):
        big = dict(DOOR, pad="x" * 9000)
        response = self.post(big)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json(), {"ok": False, "error": "So'rov juda katta."})

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get("/kalkulyator/narx/", HTTP_HOST=PUBLIC).status_code, 405)

    def test_csrf_token_is_required(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.post(DOOR, client=client).status_code, 403)
        client.get("/kalkulyator/", HTTP_HOST=PUBLIC)
        token = client.cookies["csrftoken"].value
        self.assertEqual(self.post(DOOR, client=client, HTTP_X_CSRFTOKEN=token).status_code, 200)

    def test_rate_limit_60_per_minute_per_ip(self):
        for _ in range(calculator.RATE_LIMIT):
            self.assertEqual(self.post(DOOR, REMOTE_ADDR="10.0.0.7").status_code, 200)
        response = self.post(DOOR, REMOTE_ADDR="10.0.0.7")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json(), {"ok": False, "error": "Juda ko'p so'rov. Bir daqiqadan keyin qaytadan urinib ko'ring."})
        self.assertEqual(self.post(DOOR, REMOTE_ADDR="10.0.0.8").status_code, 200)  # another visitor

    def test_qty_and_price_follow_the_settings(self):
        self.site.calc_markup_percent, self.site.calc_round_to = Decimal("0"), 1
        self.site.save()
        # 3 doors: frame 16.8 m -> 3 bars 630 000 + 6 leaves × 450 000 = 2 700 000 -> 3 330 000
        self.assertEqual(self.post(dict(DOOR, qty=3)).json()["price"], 3330000)
