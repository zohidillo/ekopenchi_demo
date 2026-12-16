"""Phones, tablets and HD laptops: the layout guard is tools/ui_check.py (six viewports, a dev tool); this checks the one
thing every page needs from the server HTML."""
import re
from decimal import Decimal

from django.test import SimpleTestCase
from django.template.loader import render_to_string

import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase


class ViewportMetaTests(SimpleTestCase):
    def test_base_has_viewport_meta(self):
        html = render_to_string("base.html")
        self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">', html)
        self.assertIn('name="theme-color"', html)


class PhoneSheetSingleCopyTests(WebFixtureTestCase):
    """The phone bottom sheet of the document forms is CSS only: every submitted field is in the DOM exactly once
    (a radio group shares one name; the <template> row with __i__ is not submitted)."""

    @staticmethod
    def names(response):
        page = re.sub(r"<template.*?</template>", "", response.content.decode(), flags=re.S)
        fields = re.findall(r"<(?:input|select|textarea)\b[^>]*>", page)
        return [re.search(r'\bname="([^"]+)"', f).group(1) for f in fields
                if re.search(r'\bname="', f) and 'type="radio"' not in f]

    def assert_single_copy(self, url, required):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        names = self.names(response)
        duplicates = sorted({n for n in names if names.count(n) > 1})
        self.assertEqual(duplicates, [], f"{url}: {duplicates}")
        for name in required:
            self.assertIn(name, names, f"{url}: no {name}")
        self.assertContains(response, "sheet-open-row")  # the phone opener of the sheet

    def test_sale_form_single_dom_copy_of_inputs(self):
        required = ("customer", "paid_amount", "due_date", "form-TOTAL_FORMS")
        self.assert_single_copy("/document/sales/create", required)
        self.assert_single_copy(f"/document/sales/update/{self.pending_order.pk}", required + ("form-0-quantity",))

    def test_purchase_form_single_dom_copy_of_inputs(self):
        self.assert_single_copy("/document/purchase/create", ("supplier", "form-TOTAL_FORMS"))
        draft = doc_models.DocPurchase.objects.create(supplier="Zavod 2", created_by=self.user)
        doc_models.DocPurchaseItem.objects.create(
            doc_purchase=draft, product=self.product1, quantity=2, purchase_price=Decimal("7000.00"))
        self.assert_single_copy(f"/document/purchase/update/{draft.pk}",
                                ("supplier", "paid_amount", "form-0-purchase_price"))

    def test_sale_form_bar_shows_customer_state(self):
        response = self.client.get("/document/sales/create")
        self.assertContains(response, "Haridor tanlanmagan")
        response = self.client.get(f"/document/sales/create?customer={self.customer.pk}")
        self.assertContains(response, "Haridor: <b>Ali Valiyev</b>", html=False)
