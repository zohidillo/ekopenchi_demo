"""Public lead endpoint (POST /ariza/ on the public host) and the forms: JSON and plain form POST for every source,
CSRF, the 8 KB limit, 404 while switched off, the exact answer keys, the no-JS error page with the values kept, the
thank-you page, a fresh form token on every render, and no session on the public site."""
import json
import re
import time
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

import src.core.models as core_models
from src.apps.tests.test_calculator_estimator import line, product_with_price
from src.apps.tests.test_public_pages import make_work
from src.apps.tests.test_public_site_routing import PUBLIC, PUBLIC_HOST_SETTINGS, PublicMediaTestMixin
from src.services import site_leads

Lead = core_models.SiteLead
BASE = "https://ekopenchi.uz"
DOOR = {"v": 1, "kind": "door", "width": 1400, "height": 2000, "qty": 2,
        "root": {"t": "split", "dir": "v", "sizes": [700, 700],
                 "items": [{"t": "leaf", "open": "door_left", "fill": "glass"},
                           {"t": "leaf", "open": "door_right", "fill": "glass"}]}}
SUCCESS = "Rahmat! Arizangiz qabul qilindi. Usta tez orada siz bilan bog'lanadi."
TOKEN_RE = re.compile(r'name="t" value="([^"]+)"')


def token(age=10):
    with mock.patch("django.core.signing.time.time", return_value=time.time() - age):
        return site_leads.lead_token()


def fields(**extra):
    data = {"name": "Test Mijoz", "phone": "+998 90 000 11 22", "comment": "", "website": "", "t": token()}
    data.update(extra)
    return data


@override_settings(PUBLIC_SITE_URL=BASE, **PUBLIC_HOST_SETTINGS)
class LeadEndpointTests(PublicMediaTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.site = core_models.SiteSettings.get_solo()
        self.site.phone_1 = "+998900000000"
        self.site.calc_enabled = True
        self.site.save()
        self.work = make_work()

    def post_json(self, data, client=None, raw=None, **extra):
        body = raw if raw is not None else json.dumps(data)
        return (client or self.client).post("/ariza/", body, content_type="application/json", HTTP_HOST=PUBLIC,
                                            **extra)

    def post_form(self, data, client=None):
        return (client or self.client).post("/ariza/", data, HTTP_HOST=PUBLIC)

    # ---- JSON ----
    def test_json_every_source(self):
        for source, extra in (("calculator", {"construction": DOOR, "template_name": "Eshik 2 tabaqali"}),
                              ("contact", {}), ("work", {"work_id": self.work.pk})):
            response = self.post_json(fields(source=source, phone=f"+998 90 000 11 {len(source):02d}", **extra))
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json(), {"ok": True, "message": SUCCESS})
        self.assertEqual(sorted(Lead.objects.values_list("source", flat=True)), ["calculator", "contact", "work"])
        self.assertEqual(Lead.objects.get(source="work").work, self.work)

    def test_json_error_keys_and_statuses(self):
        response = self.post_json(fields(source="contact", phone="123"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()), {"ok", "error", "field"})
        self.assertEqual(response.json()["field"], "phone")
        for index in range(5):
            self.post_json(fields(source="contact", phone=f"+998 90 000 22 {index:02d}"))
        response = self.post_json(fields(source="contact", phone="+998 90 000 22 99"))
        self.assertEqual(response.status_code, 429)
        self.assertEqual(set(response.json()), {"ok", "error", "field"})
        self.assertIn("+998 90 000 00 00", response.json()["error"])

    def test_answers_never_carry_lead_data(self):
        core_models.TelegramRecipient.objects.create(name="Usta", chat_id=555, receives_site_leads=True)
        response = self.post_json(fields(source="calculator", construction=DOOR))
        text = response.content.decode()
        lead = Lead.objects.get()
        for secret in (str(lead.pk), "Usta", "555", "estimate", "price"):
            self.assertNotIn(f'"{secret}', text)
        self.assertNotIn(str(lead.pk), json.dumps(list(response.json().values())[1:]))

    def test_bad_json_and_too_large(self):
        response = self.post_json(None, raw="{not json")
        self.assertEqual((response.status_code, set(response.json())), (400, {"ok", "error", "field"}))
        response = self.post_json(None, raw="[1, 2]")
        self.assertEqual(response.status_code, 400)
        big = fields(source="contact", comment="x" * 9000)
        response = self.post_json(big)
        self.assertEqual((response.status_code, response.json()["ok"]), (413, False))
        response = self.client.post("/ariza/", {"source": "contact", "comment": "x" * 9000}, HTTP_HOST=PUBLIC)
        self.assertEqual(response.status_code, 413)
        self.assertFalse(Lead.objects.exists())

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get("/ariza/", HTTP_HOST=PUBLIC).status_code, 405)

    def test_query_budget(self):
        """At most 6: settings, the duplicate/limit aggregate, the estimate (lines + warehouse prices), the lead and
        the deliveries. The test's SAVEPOINT / RELEASE pair stands for the request's own BEGIN / COMMIT."""
        core_models.TelegramRecipient.objects.create(name="Usta", chat_id=555, receives_site_leads=True)
        line("Rom profili", "frame_length_m", product=product_with_price("Rom profili", "210000"), unit_length="6",
             group="profile")
        data = fields(source="calculator", construction=DOOR)
        with CaptureQueriesContext(connection) as queries:
            response = self.post_json(data)
        self.assertEqual(response.status_code, 200)
        real = [q["sql"] for q in queries.captured_queries if "SAVEPOINT" not in q["sql"]]
        self.assertEqual(len(real), 6, "\n".join(real))
        self.assertIsNotNone(Lead.objects.get().estimate_price)

    # ---- CSRF ----
    def test_csrf_required(self):
        client = Client(enforce_csrf_checks=True)
        response = self.post_json(fields(source="contact"), client=client)
        self.assertEqual(response.status_code, 403)
        page = client.get("/", HTTP_HOST=PUBLIC)
        csrf = page.cookies["csrftoken"].value
        response = self.post_json(fields(source="contact"), client=client, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Lead.objects.count(), 1)

    # ---- switched off ----
    def test_404_and_no_forms_while_switched_off(self):
        self.site.leads_enabled = False
        self.site.save()
        self.assertEqual(self.post_json(fields(source="contact")).status_code, 404)
        self.assertEqual(self.post_form(fields(source="contact")).status_code, 404)
        for path in ("/", self.work.get_absolute_url(), "/kalkulyator/"):
            page = self.client.get(path, HTTP_HOST=PUBLIC).content.decode()
            self.assertNotIn("data-lead", page, path)
            self.assertNotIn("lead.js", page, path)
        self.assertFalse(Lead.objects.exists())

    # ---- plain form POST (no JS) ----
    def test_form_post_redirects_to_thanks(self):
        response = self.post_form(fields(source="contact"))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], "/ariza/rahmat/")
        page = self.client.get("/ariza/rahmat/", HTTP_HOST=PUBLIC).content.decode()
        self.assertIn(SUCCESS.replace("'", "&#x27;"), page)
        self.assertIn('href="tel:+998900000000"', page)
        response = self.post_form(fields(source="work", work_id=str(self.work.pk), phone="+998 90 000 33 44"))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(Lead.objects.filter(source="work", work=self.work).count(), 1)

    def test_form_error_rerenders_home_with_values(self):
        response = self.post_form(fields(source="contact", name="Ali Valiyev", phone="12", comment="Kechqurun"))
        self.assertEqual(response.status_code, 400)
        page = response.content.decode()
        self.assertIn('id="aloqa"', page)
        self.assertIn('value="Ali Valiyev"', page)
        self.assertIn('value="12"', page)
        self.assertIn(">Kechqurun</textarea>", page)
        self.assertIn("Telefon raqamini +998901234567 ko&#x27;rinishida kiriting", page)
        self.assertIn('id="aloqa-phone" class="lead-input"', page)
        self.assertRegex(page, r'id="aloqa-phone"[^>]*aria-invalid="true"')

    def test_form_error_rerenders_the_work_page(self):
        response = self.post_form(fields(source="work", work_id=str(self.work.pk), name="A"))
        self.assertEqual(response.status_code, 400)
        page = response.content.decode()
        self.assertIn(self.work.title, page)
        self.assertIn('id="ish-name"', page)
        self.assertIn("Ism 2–60 harfdan iborat bo&#x27;lsin.", page)

    def test_form_general_error_is_shown_at_the_top(self):
        response = self.post_form(fields(source="contact", t="eski"))
        page = response.content.decode()
        self.assertIn("Sahifa eskirgan. Sahifani yangilab, qaytadan yuboring.", page)
        self.assertNotIn("data-lead-alert hidden", page)

    def test_honeypot_looks_accepted(self):
        response = self.post_form(fields(source="contact", website="spam.example"))
        self.assertEqual(response.status_code, 303)
        response = self.post_json(fields(source="contact", website="spam.example"))
        self.assertEqual(response.json(), {"ok": True, "message": SUCCESS})
        self.assertFalse(Lead.objects.exists())

    # ---- pages ----
    def test_forms_on_pages_with_a_fresh_token(self):
        for path, prefix in (("/", "aloqa"), (self.work.get_absolute_url(), "ish"), ("/kalkulyator/", "calc-lead")):
            first = self.client.get(path, HTTP_HOST=PUBLIC)
            second = self.client.get(path, HTTP_HOST=PUBLIC)
            self.assertIn("csrftoken", first.cookies, path)
            page = first.content.decode()
            self.assertIn(f'id="{prefix}-name"', page)
            self.assertIn('name="website"', page)
            tokens = TOKEN_RE.findall(page), TOKEN_RE.findall(second.content.decode())
            self.assertEqual(len(tokens[0]), 1, path)
            self.assertEqual(site_leads.token_error(tokens[0][0]), site_leads.TOO_FAST)  # valid, just shown now
            self.assertNotIn("public", first.get("Cache-Control", ""))
            self.assertNotIn("max-age", first.get("Cache-Control", ""))
        work_page = self.client.get(self.work.get_absolute_url(), HTTP_HOST=PUBLIC).content.decode()
        self.assertIn(f'name="work_id" value="{self.work.pk}"', work_page)
        calc = self.client.get("/kalkulyator/", HTTP_HOST=PUBLIC)
        self.assertEqual(calc.context["calc_config"]["lead"]["t"], calc.context["lead_token"])

    def test_tokens_differ_between_renders(self):
        with mock.patch("django.core.signing.time.time", return_value=1_800_000_000):
            first = TOKEN_RE.findall(self.client.get("/", HTTP_HOST=PUBLIC).content.decode())[0]
        with mock.patch("django.core.signing.time.time", return_value=1_800_000_005):
            second = TOKEN_RE.findall(self.client.get("/", HTTP_HOST=PUBLIC).content.decode())[0]
        self.assertNotEqual(first, second)

    def test_public_site_never_sets_a_session(self):
        responses = [self.client.get(path, HTTP_HOST=PUBLIC) for path in ("/", self.work.get_absolute_url(),
                                                                          "/kalkulyator/", "/ariza/rahmat/")]
        responses.append(self.post_form(fields(source="contact")))
        responses.append(self.post_json(fields(source="contact", phone="+998 90 000 55 66")))
        responses.append(self.post_form(fields(source="contact", phone="1")))
        for response in responses:
            self.assertNotIn("sessionid", response.cookies)
        self.assertNotIn("sessionid", self.client.cookies)

    def test_robots_keeps_crawlers_out_of_the_endpoint(self):
        self.assertIn("Disallow: /ariza/", self.client.get("/robots.txt", HTTP_HOST=PUBLIC).content.decode())
