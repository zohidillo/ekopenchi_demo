"""CRM "Sayt -> Kalkulyator": superuser only (a seller gets 403), the enable switch guarded by the readiness
checklist, material and model forms, and the admin's detailed estimate."""
import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase
from src.apps.tests.test_calculator_estimator import ALL_KINDS, line, product_with_price
from src.apps.tests.test_calculator_public import DOOR

Component = core_models.CalcComponent
Template = core_models.CalcTemplate


def settings_data(**overrides):
    data = {"calc_markup_percent": "30", "calc_round_to": "10000", "calc_note": "Narx taxminiy.", "calc_phone": "",
            "calc_min_side_mm": "300", "calc_max_width_mm": "3500", "calc_max_height_mm": "2800",
            "calc_min_leaf_mm": "300", "calc_glass_inset_mm": "50"}
    data.update(overrides)
    return data


def make_ready():
    """Every default line active with a price (the profiles from a CRM product), so the checklist is all ✓."""
    frame = product_with_price("Rom profili", "210000")
    for component in Component.objects.all():
        if component.unit_length_m:
            component.price_source, component.product = "product", frame
        else:
            component.manual_price = Decimal("10000")
        component.is_active = True
        component.save()


class CalcCrmTests(WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.site = core_models.SiteSettings.get_solo()
        self.component = Component.objects.get(name="Rom profili")
        self.template = Template.objects.get(name="Eshik 1 tabaqali")

    def urls(self):
        get_urls = ["/site/calculator/", "/site/calculator/components/", "/site/calculator/components/create/",
                    f"/site/calculator/components/{self.component.pk}/update/", "/site/calculator/templates/",
                    "/site/calculator/templates/create/", f"/site/calculator/templates/{self.template.pk}/update/",
                    "/site/calculator/test/"]
        post_urls = get_urls + [f"/site/calculator/components/{self.component.pk}/delete/",
                                f"/site/calculator/templates/{self.template.pk}/delete/", "/site/calculator/estimate/"]
        return get_urls, post_urls

    # ---- access ----
    def test_seller_gets_403_admin_200(self):
        get_urls, post_urls = self.urls()
        for url in get_urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        seller = get_user_model().objects.create_user(username="seller", password="pass12345", role="seller")
        self.client.force_login(seller)
        for url in get_urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        for url in post_urls:
            self.assertEqual(self.client.post(url, {"name": "x", "calc_enabled": "on"}).status_code, 403, url)
        self.assertTrue(Component.objects.filter(pk=self.component.pk).exists())
        self.assertTrue(Template.objects.filter(pk=self.template.pk).exists())
        self.assertNotIn("/site/calculator/", self.client.get("/home").content.decode())

    def test_sidebar_link_opens_the_section(self):
        page = self.client.get("/site/calculator/components/").content.decode()
        self.assertIn('<details id="siteSection" open>', page)
        self.assertIn('<a href="/site/calculator/" class="menu-active">', page)

    # ---- settings and the enable switch ----
    def test_enable_refused_with_the_missing_list_until_ready(self):
        response = self.client.post("/site/calculator/", settings_data(calc_enabled="on"))
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors["calc_enabled"]
        self.assertEqual(errors[0], "Kalkulyatorni yoqib bo'lmaydi — avval quyidagilarni to'ldiring:")
        self.assertIn("Deraza: faol material yo'q", errors)
        self.site.refresh_from_db()
        self.assertFalse(self.site.calc_enabled)

        make_ready()
        Template.objects.filter(kind="balcony").update(is_active=False)
        errors = self.client.post("/site/calculator/", settings_data(calc_enabled="on")).context["form"].errors
        self.assertEqual(list(errors["calc_enabled"])[1:], ["Balkon bloki: faol model yo'q"])
        Template.objects.filter(kind="balcony").update(is_active=True)
        response = self.client.post("/site/calculator/", settings_data(calc_enabled="on", calc_markup_percent="25"))
        self.assertRedirects(response, "/site/calculator/", fetch_redirect_response=False)
        self.site.refresh_from_db()
        self.assertEqual((self.site.calc_enabled, self.site.calc_markup_percent), (True, Decimal("25")))

    def test_overview_shows_the_checklist_with_links(self):
        line("Oyna", "glass_area_m2", price="100000")
        Component.objects.filter(name="Oyna").update(manual_price=None, is_active=False)
        Component.objects.filter(pk=self.component.pk).update(is_active=True, price_source="product",
                                                             product=product_with_price("Rom", "0"))
        page = self.client.get("/site/calculator/").content.decode()
        self.assertIn("Tayyorlik", page)
        self.assertIn(f'href="/site/calculator/components/{self.component.pk}/update/"', page)
        self.assertIn("&quot;Rom&quot; omborda sotish narxi yo&#x27;q", page)

    def test_settings_validation(self):
        response = self.client.post("/site/calculator/", settings_data(calc_min_side_mm="3600", calc_markup_percent="400"))
        form = response.context["form"]
        self.assertEqual(form.errors["calc_markup_percent"], ["Ustama 300 foizdan oshmasin."])
        self.assertIn("Eng kichik tomon eng katta en va bo'ydan kichik bo'lsin.", form.non_field_errors())

    # ---- materials ----
    def component_data(self, **overrides):
        data = {"name": "Oyna", "group": "glass", "kinds": ["window", "door"], "quantity_key": "glass_area_m2",
                "factor": "1", "waste_percent": "0", "price_source": "manual", "product": "", "manual_price": "180000",
                "unit_length_m": "", "is_active": "on", "position": "1"}
        data.update(overrides)
        return data

    def test_component_form_validation(self):
        url = "/site/calculator/components/create/"
        errors = self.client.post(url, self.component_data(price_source="product")).context["form"].errors
        self.assertEqual(errors["product"], ["Narx CRM mahsulotidan olinsa, mahsulotni tanlang."])
        errors = self.client.post(url, self.component_data(manual_price="")).context["form"].errors
        self.assertEqual(errors["manual_price"], ["Qo'lda narx tanlangan: 0 dan katta narx kiriting."])
        errors = self.client.post(url, self.component_data(quantity_key="turn_sash_count", unit_length_m="6")).context["form"].errors
        self.assertEqual(errors["unit_length_m"], [
            "Dona uzunligi faqat metrda o'lchanadigan miqdorlarga (nomi \"m\" bilan tugaydi) qo'yiladi."])
        errors = self.client.post(url, self.component_data(kinds=[])).context["form"].errors
        self.assertEqual(errors["kinds"], ["Kamida bitta turni tanlang (deraza, eshik yoki balkon bloki)."])
        self.assertFalse(Component.objects.filter(name="Oyna").exists())

    def test_component_create_keeps_only_the_chosen_price_source(self):
        product = product_with_price("Impost profili", "150000")
        response = self.client.post("/site/calculator/components/create/", self.component_data(
            name="Impost 2", group="profile", quantity_key="impost_length_m", price_source="product",
            product=str(product.pk), manual_price="99", unit_length_m="6"))
        self.assertRedirects(response, "/site/calculator/components/", fetch_redirect_response=False)
        created = Component.objects.get(name="Impost 2")
        self.assertEqual((created.product, created.manual_price, created.unit_length_m, created.kinds),
                         (product, None, Decimal("6.00"), ["window", "door"]))
        page = self.client.get(f"/site/calculator/components/{created.pk}/update/").content.decode()
        self.assertIn("Hozirgi sotish narxi: 150 000 so'm", page)

    def test_component_list_paginated_grouped_with_prices(self):
        line("Profil", "frame_length_m", product=product_with_price("Profil", "200000"), unit_length="6")
        for index in range(25):
            line(f"Qo'shimcha {index}", "item_count", price="1000", kinds=ALL_KINDS)
        with self.assertNumQueries(5):  # session, user, count, page with products, warehouse prices
            response = self.client.get("/site/calculator/components/")
        self.assertEqual(len(response.context["components"]), 20)
        self.assertEqual(response.context["paginator"].count, 39)
        page = response.content.decode()
        self.assertIn("narx yo'q", page)
        self.assertIn("1 000", page)

    def test_component_delete(self):
        response = self.client.post(f"/site/calculator/components/{self.component.pk}/delete/")
        self.assertRedirects(response, "/site/calculator/components/", fetch_redirect_response=False)
        self.assertFalse(Component.objects.filter(pk=self.component.pk).exists())

    # ---- models ----
    def template_data(self, drawing, **overrides):
        data = {"name": "Yangi eshik", "kind": "door", "position": "5", "is_active": "on",
                "structure": json.dumps(drawing)}
        data.update(overrides)
        return data

    def test_template_form_validates_the_drawing(self):
        url = "/site/calculator/templates/create/"
        bad = json.loads(json.dumps(DOOR))
        bad["root"]["sizes"] = [400, 450]
        errors = self.client.post(url, self.template_data(bad)).context["form"].errors
        self.assertEqual(errors["structure"], [
            "Chizmada xato: Qismlar eni yig'indisi 90 sm bo'lishi kerak (hozir 85 sm)."])
        errors = self.client.post(url, self.template_data(DOOR, kind="window")).context["form"].errors
        self.assertEqual(errors["structure"], ["Model turi chizmadagi tur bilan bir xil bo'lsin."])
        errors = self.client.post(url, self.template_data(DOOR, structure="{")).context["form"].errors
        self.assertTrue(errors["structure"])
        response = self.client.post(url, self.template_data(DOOR))
        self.assertRedirects(response, "/site/calculator/templates/", fetch_redirect_response=False)
        self.assertEqual(Template.objects.get(name="Yangi eshik").structure, DOOR)

    def test_template_pages_embed_the_editor(self):
        page = self.client.get(f"/site/calculator/templates/{self.template.pk}/update/").content.decode()
        self.assertIn('data-calc-output', page)
        self.assertIn('<script id="calc-config" type="application/json">', page)
        self.assertIn('"mode": "editor"', page)
        self.assertIn("Eni 30–350 sm", page)
        listing = self.client.get("/site/calculator/templates/").content.decode()
        self.assertIn("data-calc-thumb=", listing)
        self.assertIn("90 × 200 sm", listing)

    def test_template_delete(self):
        self.client.post(f"/site/calculator/templates/{self.template.pk}/delete/")
        self.assertFalse(Template.objects.filter(pk=self.template.pk).exists())

    # ---- "Sinab ko'rish" ----
    def test_admin_estimate_has_the_breakdown_even_while_off(self):
        make_ready()
        self.assertFalse(self.site.calc_enabled)
        response = self.client.post("/site/calculator/estimate/", json.dumps(DOOR), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(set(data), {"ok", "reason", "missing", "price", "price_text", "subtotal", "markup_percent",
                                     "markup_amount", "total", "lines"})
        self.assertEqual(data["markup_percent"], "30")
        frame = next(item for item in data["lines"] if item["name"].startswith("Rom profili"))
        # frame 5.6 m + impost 1.9 m + door sash 2 × 2 × (0.45 + 1.9) = 9.4 m, one product: 16.9 m -> 3 bars
        self.assertEqual((frame["raw_total"], frame["pieces"], frame["unit_length_m"]), ("16.900", 3, "6"))
        self.assertEqual([part["name"] for part in frame["parts"]], ["Rom profili", "Impost", "Eshik profili"])
        page = self.client.get("/site/calculator/test/").content.decode()
        self.assertIn('"endpoint": "/site/calculator/estimate/"', page)
        self.assertIn("calc-test.js", page)

    def test_admin_estimate_lists_lines_without_price(self):
        response = self.client.post("/site/calculator/estimate/", json.dumps(DOOR), content_type="application/json")
        self.assertEqual(response.json(), {"ok": False, "reason": "not_configured", "missing": []})
        line("Oyna", "glass_area_m2", price="100000")
        Component.objects.filter(pk=self.component.pk).update(is_active=True, price_source="product",
                                                             product=product_with_price("Rom", "0"))
        self.assertEqual(self.client.post("/site/calculator/estimate/", json.dumps(DOOR),
                                          content_type="application/json").json()["missing"], ["Rom profili"])
        bad = dict(DOOR, width=10)
        response = self.client.post("/site/calculator/estimate/", json.dumps(bad), content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "Eni 30–350 sm oralig'ida bo'lsin.")


class CalcCrmDarkThemeAssetsTests(TestCase):
    def test_crm_bundle_maps_the_constructor_colours(self):
        from django.conf import settings
        import os
        with open(os.path.join(settings.BASE_DIR, "static", "css", "app.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn(".cz-svg", css)
        self.assertIn("--cz-glass", css)
