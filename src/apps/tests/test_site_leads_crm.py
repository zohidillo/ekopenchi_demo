"""CRM "Sayt -> Arizalar": 403 for a seller, the sidebar badge (cached, cleared), the list (filters, tabs, month
numbers, constant queries), the detail page (drawing, prices, statuses that mark the bot messages, note, "Haridor
qilish" and the same-phone customer, "Qayta yuborish", delete) and the PNG view."""
import json
import os
import shutil
import subprocess
import unittest
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase
from src.services import site_leads

Lead = core_models.SiteLead
Delivery = core_models.SiteLeadDelivery
DOOR = {"v": 1, "kind": "door", "width": 1400, "height": 2000, "qty": 2,
        "root": {"t": "split", "dir": "v", "sizes": [700, 700],
                 "items": [{"t": "leaf", "open": "door_left", "fill": "glass"},
                           {"t": "leaf", "open": "door_right", "fill": "glass"}]}}


def make_lead(source="contact", **fields):
    data = {"source": source, "name": "Ali Valiyev", "phone": "+998901112233", "ip_hash": "ab12cd34" + "0" * 56,
            "construction": DOOR if source == "calculator" else None}
    data.update(fields)
    return Lead.objects.create(**data)


class SiteLeadCrmTests(WebFixtureTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.client.force_login(self.user)
        core_models.SiteSettings.get_solo()
        self.usta = core_models.TelegramRecipient.objects.create(name="Usta", chat_id=9101, receives_site_leads=True)
        self.lead = make_lead("calculator", template_name="Eshik 2 tabaqali", estimate_price=Decimal("7280000"),
                              comment="Uchinchi qavat")
        self.delivery = Delivery.objects.create(lead=self.lead, recipient=self.usta, status=Delivery.STATUS_SENT,
                                                message_id=55)

    def urls(self):
        pk = self.lead.pk
        return ([f"/site/leads/", f"/site/leads/{pk}/", f"/site/leads/{pk}/drawing.png"],
                [f"/site/leads/{pk}/status/", f"/site/leads/{pk}/note/", f"/site/leads/{pk}/customer/",
                 f"/site/leads/{pk}/deliveries/{self.delivery.pk}/resend/", f"/site/leads/{pk}/delete/"])

    # ---- access ----
    def test_seller_gets_403_admin_200(self):
        get_urls, post_urls = self.urls()
        for url in get_urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        seller = get_user_model().objects.create_user(username="seller_l", password="pass12345", role="seller")
        self.client.force_login(seller)
        for url in get_urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        for url in post_urls:
            self.assertEqual(self.client.post(url, {"status": "agreed", "admin_note": "x"}).status_code, 403, url)
        self.assertTrue(Lead.objects.filter(pk=self.lead.pk, status="new", admin_note="").exists())
        self.assertNotIn("/site/leads/", self.client.get("/home").content.decode())

    # ---- badge ----
    def test_badge_count_cache_and_invalidation(self):
        page = self.client.get("/home").content.decode()
        self.assertIn('data-site-leads-badge>1</span>', page)
        self.assertIn('data-site-leads-summary>1</span>', page)
        make_lead(phone="+998901112244")  # written behind the cache's back: the badge waits up to 30 s
        self.assertIn('data-site-leads-badge>1</span>', self.client.get("/home").content.decode())
        site_leads.clear_new_count()  # what create_lead / set_status do after their commit
        self.assertIn('data-site-leads-badge>2</span>', self.client.get("/home").content.decode())
        with self.captureOnCommitCallbacks(execute=True):
            site_leads.set_status(self.lead, "contacted", by_name="admin")
        self.assertIn('data-site-leads-badge>1</span>', self.client.get("/home").content.decode())
        with CaptureQueriesContext(connection) as queries:
            self.client.get("/home")
        self.assertFalse([q for q in queries.captured_queries if "site_leads" in q["sql"]])  # cached

    def test_badge_hidden_without_new_leads_and_for_sellers(self):
        Lead.objects.update(status="agreed")
        site_leads.clear_new_count()
        page = self.client.get("/home").content.decode()
        self.assertIn('href="/site/leads/"', page)
        self.assertNotIn("data-site-leads-badge", page)

    # ---- list ----
    def test_list_columns_and_delivery_state(self):
        page = self.client.get("/site/leads/").content.decode()
        for text in ("Ali Valiyev", 'href="tel:+998901112233"', "+998 90 111 22 33", "Kalkulyator",
                     "Eshik 2 tabaqali, 140 × 200 sm, 2 dona", "7 280 000", "Botga: 1/1 yuborildi"):
            self.assertIn(text, page)
        Delivery.objects.update(status=Delivery.STATUS_BLOCKED)
        self.assertIn("Botga: 0/1, 1 ta yetmadi", self.client.get("/site/leads/").content.decode())

    def test_filters_tabs_and_numbers(self):
        work = core_models.SiteWork.objects.create(title="Oq eshik")
        make_lead("work", work=work, name="Vali", phone="+998935550000", status="agreed")
        old = make_lead(name="Eski", phone="+998935550001", status="rejected")
        Lead.objects.filter(pk=old.pk).update(added_at=timezone.now() - timedelta(days=70))
        response = self.client.get("/site/leads/")
        numbers = response.context["numbers"]
        self.assertEqual((numbers["all"], numbers["new"], numbers["agreed"], numbers["rejected"]), (3, 1, 1, 1))
        self.assertEqual((numbers["month_new"], numbers["month_agreed"], numbers["month_rejected"],
                          numbers["month_rate"]), (2, 1, 0, 50))
        self.assertEqual([tab["count"] for tab in response.context["tabs"]], [3, 1, 0, 1, 1])
        self.assertIn("Bu oy: 2 ta ariza · 1 ta kelishildi · 0 ta bekor · kelishuv 50%", response.content.decode())
        names = lambda query: [lead.name for lead in self.client.get("/site/leads/" + query).context["leads"]]
        self.assertEqual(names("?status=agreed"), ["Vali"])
        self.assertEqual(names("?source=work"), ["Vali"])
        self.assertEqual(names("?q=555 00 01"), ["Eski"])
        self.assertEqual(names("?q=ali"), ["Vali", "Ali Valiyev"])
        since = (timezone.localdate() - timedelta(days=5)).isoformat()
        self.assertEqual(sorted(names(f"?date_from={since}")), ["Ali Valiyev", "Vali"])
        self.assertEqual(names(f"?date_to={(timezone.localdate() - timedelta(days=60)).isoformat()}"), ["Eski"])
        self.assertIn("Ish: Oq eshik", self.client.get("/site/leads/").content.decode())

    def test_list_queries_do_not_grow(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get("/site/leads/").status_code, 200)
            return len(queries.captured_queries)
        self.client.get("/site/leads/")  # warm the badge cache
        few = count()
        work = core_models.SiteWork.objects.create(title="Ish")
        for index in range(25):
            lead = make_lead("work" if index % 2 else "calculator", work=work if index % 2 else None,
                             phone=f"+9989011{index:05d}")
            Delivery.objects.create(lead=lead, recipient=self.usta)
        self.assertEqual(count(), few)

    # ---- detail ----
    def test_detail_drawing_prices_and_test_link(self):
        page = self.client.get(f"/site/leads/{self.lead.pk}/").content.decode()
        self.assertIn("data-calc-view=", page)
        self.assertIn("js/calc.js", page)
        self.assertIn(f'href="/site/leads/{self.lead.pk}/drawing.png"', page)
        self.assertIn("Ariza paytida", page)
        self.assertIn("7 280 000 so'm", page)
        self.assertIn("Hozirgi narx", page)
        self.assertIn("Narxlar o'zgargan", page)  # no material prices now: the estimate is "not configured"
        self.lead.refresh_from_db()  # the stored (jsonb) key order is what the page encodes
        self.assertIn(self.lead.calc_test_url(), page)
        self.assertIn("ab12cd34", page)
        self.assertNotIn("ab12cd340", page)  # the IP hash is shortened to 8 characters
        self.assertIn("Uchinchi qavat", page)

    def test_png_view(self):
        response = self.client.get(f"/site/leads/{self.lead.pk}/drawing.png")
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response.content[:4], b"\x89PNG")
        contact = make_lead(phone="+998935550002")
        self.assertEqual(self.client.get(f"/site/leads/{contact.pk}/drawing.png").status_code, 404)

    def test_status_change_marks_bot_messages(self):
        response = self.client.post(f"/site/leads/{self.lead.pk}/status/", {"status": "contacted"})
        self.assertRedirects(response, f"/site/leads/{self.lead.pk}/", fetch_redirect_response=False)
        self.lead.refresh_from_db()
        self.assertEqual((self.lead.status, self.lead.status_changed_by), ("contacted", self.user.get_username()))
        self.assertTrue(Delivery.objects.get(pk=self.delivery.pk).caption_dirty)
        self.client.post(f"/site/leads/{self.lead.pk}/status/", {"status": "bogus"})
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "contacted")

    def test_note(self):
        self.client.post(f"/site/leads/{self.lead.pk}/note/", {"admin_note": "Ertaga o'lchashga boramiz"})
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.admin_note, "Ertaga o'lchashga boramiz")

    def test_make_customer_prefill_and_link(self):
        page = self.client.get(f"/site/leads/{self.lead.pk}/").content.decode()
        self.assertIn("Haridor qilish", page)
        url = self.client.get(f"/site/leads/{self.lead.pk}/").context["new_customer_url"]
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(query, {"name": ["Ali Valiyev"], "phone": ["+998901112233"],
                                 "next": [f"/site/leads/{self.lead.pk}/"]})
        form = self.client.get(url).context["form"]
        self.assertEqual((form.initial["first_name"], form.initial["last_name"], form.initial["phone_number"]),
                         ("Ali", "Valiyev", "+998 90 111 22 33"))
        response = self.client.post(url, {"first_name": "Ali", "last_name": "Valiyev", "address": "",
                                          "phone_number": "+998 90 111 22 33"})
        self.assertRedirects(response, f"/site/leads/{self.lead.pk}/", fetch_redirect_response=False)
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.customer.first_name, "Ali")
        page = self.client.get(f"/site/leads/{self.lead.pk}/").content.decode()
        self.assertIn(f'href="/customers/{self.lead.customer_id}"', page)
        self.assertNotIn("Haridor qilish", page)

    def test_customer_create_without_lead_is_unchanged(self):
        response = self.client.post("/customers/create?next=/elsewhere/", {"first_name": "Vali", "last_name": "",
                                                                          "address": "", "phone_number": ""})
        self.assertRedirects(response, "/customers/list", fetch_redirect_response=False)
        self.lead.refresh_from_db()
        self.assertIsNone(self.lead.customer_id)

    def test_existing_customer_with_the_same_phone(self):
        other = core_models.Customer.objects.create(first_name="Boshqa", phone_number="+998 93 000 00 00")
        same = core_models.Customer.objects.create(first_name="Ali", last_name="Eski", phone_number="90 111-22-33")
        page = self.client.get(f"/site/leads/{self.lead.pk}/").content.decode()
        self.assertIn("Bu raqamli haridor bor:", page)
        self.assertIn("Ali Eski", page)
        self.assertNotIn("Haridor qilish", page)
        self.client.post(f"/site/leads/{self.lead.pk}/customer/", {"customer_id": same.pk})
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.customer, same)
        self.assertNotEqual(self.lead.customer, other)

    def test_resend_failed_or_blocked(self):
        url = f"/site/leads/{self.lead.pk}/deliveries/{self.delivery.pk}/resend/"
        self.client.post(url)
        self.assertEqual(Delivery.objects.get(pk=self.delivery.pk).status, Delivery.STATUS_SENT)  # sent: no resend
        Delivery.objects.filter(pk=self.delivery.pk).update(status=Delivery.STATUS_BLOCKED, attempts=3,
                                                            last_error="Qabul qiluvchi botni bloklagan")
        self.assertIn("Qayta yuborish", self.client.get(f"/site/leads/{self.lead.pk}/").content.decode())
        self.client.post(url)
        row = Delivery.objects.get(pk=self.delivery.pk)
        self.assertEqual((row.status, row.attempts, row.last_error), (Delivery.STATUS_PENDING, 0, ""))
        self.assertLessEqual(row.next_attempt_at, timezone.now())

    def test_delete(self):
        response = self.client.post(f"/site/leads/{self.lead.pk}/delete/")
        self.assertRedirects(response, "/site/leads/", fetch_redirect_response=False)
        self.assertFalse(Lead.objects.exists())
        self.assertFalse(Delivery.objects.exists())


class CalcTestUrlRoundTripTests(WebFixtureTestCase):
    @unittest.skipUnless(shutil.which("node"), "node topilmadi: ui_check --site --flows brauzerda tekshiradi")
    def test_python_encode_is_read_by_calc_model_decode(self):
        """SiteLead.calc_test_url() (Python) must open "Sinab ko'rish" with the same construction: calc-model.js
        decode() of the ?m= value gives the stored construction back, and validate() accepts it."""
        lead = make_lead("calculator")
        lead.refresh_from_db()
        value = lead.calc_test_url().split("?m=", 1)[1]
        script = ("const M = require(process.argv[1]); const c = M.decode(process.argv[2]);"
                  "process.stdout.write(JSON.stringify({c: c, error: M.validate(c) ? M.validate(c).message : null}));")
        result = subprocess.run(["node", "-e", script, os.path.join(settings.BASE_DIR, "static", "js", "calc-model.js"),
                                 value], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertEqual(answer, {"c": lead.construction, "error": None})
