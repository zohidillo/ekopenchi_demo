import os
import re
from decimal import Decimal

from django.conf import settings
from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.core.api.serializers.customer import CustomerSerializer
from src.mobile_api.orders.serializers import MobileCustomerSerializer
from src.apps.tests.base import WebFixtureTestCase, formset_data


class PurchaseTotalTests(WebFixtureTestCase):
    """BUG-B: the total of a new purchase is written at once, not on the next save."""

    def create_purchase(self, supplier="Zavod 3"):
        response = self.client.post("/document/purchase/create", {
            "supplier": supplier,
            **formset_data([
                {"product": self.product1.pk, "quantity": "3", "purchase_price": "7000"},
                {"product": self.product2.pk, "quantity": "2", "purchase_price": "4500.50"},
            ]),
        })
        purchase = doc_models.DocPurchase.objects.order_by("-id").first()
        self.assertRedirects(response, f"/document/purchase/update/{purchase.pk}", fetch_redirect_response=False)
        return purchase

    def test_new_purchase_total_is_saved_immediately(self):
        stock = self.stock(self.warehouse1)
        purchase = self.create_purchase()

        purchase.refresh_from_db()
        self.assertEqual(purchase.total_purchase_sum, Decimal("30001.00"))
        self.assertEqual(purchase.status, "pending")
        self.assertFalse(purchase.writen_to_warehouse)
        # a pending purchase still does not touch the warehouse
        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertFalse(doc_models.ProductResidual.objects.filter(party=purchase).exists())

    def test_purchase_total_visible_in_list_after_create(self):
        purchase = self.create_purchase(supplier="Yangi zavod")

        page = self.client.get("/document/purchase/list").content.decode()

        self.assertIn("Yangi zavod", page)
        self.assertIn("30,001.00", page)

        # the dashboard counts completed purchases: completing it adds exactly this total
        before = self.client.get("/home").context["total_purchase_sum"]
        items = list(purchase.items.order_by("id"))
        self.client.post(f"/document/purchase/update/{purchase.pk}", {
            "supplier": "Yangi zavod", "paid_amount": "0", "status": "completed",
            **formset_data([
                {"id": items[0].pk, "product": items[0].product_id, "quantity": "3", "purchase_price": "7000"},
                {"id": items[1].pk, "product": items[1].product_id, "quantity": "2", "purchase_price": "4500.50"},
            ], initial=2),
        })
        after = self.client.get("/home").context["total_purchase_sum"]
        self.assertEqual(Decimal(after.replace(",", "")) - Decimal(before.replace(",", "")), Decimal("30001.00"))


class FormKeepsStateOnServerErrorTests(WebFixtureTestCase):
    """BUG-C: a server-side error shows the same form again with every typed value, nothing is written."""

    def test_order_create_error_keeps_lines(self):
        orders = doc_models.DocOrder.objects.count()
        stock1, stock2 = self.stock(self.warehouse1), self.stock(self.warehouse2)

        response = self.client.post("/document/sales/create", {
            "customer": self.customer.pk,
            "status": "completed",
            "payment_method": "card",
            "paid_amount": "1000",
            **formset_data([
                {"product": self.warehouse2.pk, "quantity": "3"},
                {"product": self.warehouse1.pk, "quantity": "500"},
            ]),
        })

        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        self.assertIn('value="Ali Valiyev"', page)
        self.assertIn(f'name="customer" id="customer-select"\n                                           value="{self.customer.pk}"', page)
        self.assertIn('value="500"', page)
        self.assertIn('value="3"', page)
        self.assertIn('value="1000"', page)
        self.assertIn('value="card" aria-label="Plastik karta" checked', page)
        # the error sits under the quantity of the line that caused it
        forms = response.context["formset"].forms
        self.assertIn("Omborda yetarli emas: Rama 60", forms[1].errors["quantity"][0])
        self.assertFalse(forms[0].errors)
        self.assertIn('data-server="1"', page)
        self.assertIn("Buyurtmani yakunlab bo&#x27;lmadi", page)
        # nothing was written
        self.assertEqual(doc_models.DocOrder.objects.count(), orders)
        self.assertEqual(self.stock(self.warehouse1), stock1)
        self.assertEqual(self.stock(self.warehouse2), stock2)

    def test_purchase_create_error_keeps_lines(self):
        purchases = doc_models.DocPurchase.objects.count()

        response = self.client.post("/document/purchase/create", {
            "supplier": "Akfa zavodi",
            "paid_amount": "999999",
            **formset_data([
                {"product": self.product1.pk, "quantity": "4", "purchase_price": "7000"},
                {"product": self.product2.pk, "quantity": "6", "purchase_price": "3100.50"},
            ]),
        })

        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        self.assertIn('value="Akfa zavodi"', page)
        self.assertIn('value="4"', page)
        self.assertIn('value="6"', page)
        self.assertIn('value="3100.50"', page)
        self.assertIn("Rama 60", page)
        self.assertIn("Stvorka 60", page)
        self.assertEqual(response.context["doc_purchase_form"].errors["paid_amount"],
                         ["To'langan summa xarid summasidan oshmasligi kerak."])
        self.assertEqual(doc_models.DocPurchase.objects.count(), purchases)

    def test_order_return_create_error_keeps_lines(self):
        returns = doc_models.DocOrderReturn.objects.count()
        waybill = self.completed_order.waybill_number

        # warehouse2 was never sold in this order: its line is refused by the server
        response = self.client.post("/document/sales-return/create", {
            "waybill_number": waybill,
            "reason": "Rangi mos emas",
            "status": "pending",
            **formset_data([
                {"product": self.warehouse1.pk, "quantity": "1"},
                {"product": self.warehouse2.pk, "quantity": "2"},
            ]),
        })

        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        self.assertIn(f'value="{waybill}"', page)
        self.assertIn('value="Rangi mos emas"', page)
        self.assertIn('value="2"', page)
        self.assertIn('value="1"', page)
        forms = response.context["formset"].forms
        self.assertEqual(forms[1].errors["product"], ["Bu mahsulot qaytarilayotgan buyurtmada yo'q."])
        # a new document has no saved rows: the page JS must renumber them, not treat them as saved
        self.assertNotIn('data-saved="1"', page)
        self.assertEqual(doc_models.DocOrderReturn.objects.count(), returns)

    def test_order_return_unknown_waybill_error_is_under_the_field(self):
        response = self.client.post("/document/sales-return/create", {
            "waybill_number": "YX-9999", "reason": "", "status": "pending",
            **formset_data([{"product": self.warehouse1.pk, "quantity": "1"}]),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["return_order_form"].errors["waybill_number"],
                         ["Bu raqamli buyurtma topilmadi."])

    def test_order_update_error_keeps_draft_page_and_lines(self):
        doc_models.Warehouse.objects.filter(pk=self.warehouse1.pk).update(quantity=1)
        rows = [{"id": self.pending_item.pk, "product": self.warehouse1.pk, "quantity": "7"}]
        response = self.client.post(f"/document/sales/update/{self.pending_order.pk}", {
            "customer": self.customer.pk, "status": "completed", "payment_method": "cash",
            "paid_amount": "0", "due_date": "", **formset_data(rows, initial=1),
        })

        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        # still the editable draft, not the completed receipt
        self.assertIn('id="sale-form"', page)
        self.assertIn('value="7"', page)
        self.assertIn("Omborda yetarli emas", response.context["formset"].forms[0].errors["quantity"][0])
        self.pending_order.refresh_from_db()
        self.assertEqual(self.pending_order.status, "pending")
        self.assertEqual(self.pending_order.items.get().quantity, Decimal("2.00"))


class CustomerSearchApiTests(WebFixtureTestCase):
    """BUG-D: /api/customer/list/ by full name in any order and by phone, limited, debtors first, no N+1."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.phone_customer = core_models.Customer.objects.create(
            first_name="Sardor", last_name="Karimov", phone_number="+998 (90) 123-45-67", created_by=cls.user)
        cls.plain_phone_customer = core_models.Customer.objects.create(
            first_name="Botir", last_name="Qodirov", phone_number="998931112233", created_by=cls.user)

    def search(self, **params):
        response = self.client.get("/api/customer/list/", params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_customer_search_by_full_name_in_any_order(self):
        for query in ("Ali Valiyev", "Valiyev Ali", "valiyev   ALI", "Val Al"):
            with self.subTest(query=query):
                ids = [row["id"] for row in self.search(search=query)]
                self.assertIn(self.customer.pk, ids)
                self.assertNotIn(self.phone_customer.pk, ids)
        # "Ali Valiyev" must not find Vali Aliyev: "valiyev" is in neither of his names
        self.assertEqual([row["id"] for row in self.search(search="Ali Valiyev")], [self.customer.pk])
        self.assertEqual(self.search(search="Ali Karimov"), [])

    def test_customer_search_by_phone_with_spaces_and_plus(self):
        for query in ("+998 90 123 45 67", "90 123 45 67", "(90) 123-45-67", "901234567", "4567", "Karimov 90123"):
            with self.subTest(query=query):
                self.assertEqual([row["id"] for row in self.search(search=query)], [self.phone_customer.pk])
        self.assertEqual([row["id"] for row in self.search(search="+998 93 111 22 33")],
                         [self.plain_phone_customer.pk])

    def test_customer_search_respects_limit(self):
        core_models.Customer.objects.bulk_create([
            core_models.Customer(first_name=f"Test{i:03d}", last_name="Limit") for i in range(120)])

        self.assertEqual(len(self.search(search="Limit")), 30)
        self.assertEqual(len(self.search(search="Limit", limit=5)), 5)
        self.assertEqual(len(self.search(search="Limit", limit=500)), 100)
        self.assertEqual(len(self.search(search="Limit", limit="abc")), 30)
        self.assertEqual(len(self.search()), 30)

    def test_customer_search_debtors_first(self):
        # Ali Valiyev (20 000 from the completed sale) and Vali Aliyev (15 000 manual debt) owe money
        rows = self.search(search="al")
        debts = [Decimal(str(row["get_total_debt"])) for row in rows]
        self.assertEqual(rows[0]["id"], self.customer.pk)
        self.assertEqual(debts[0], Decimal("20000"))
        self.assertEqual(rows[1]["id"], self.customer2.pk)
        self.assertEqual(debts[1], Decimal("15000"))
        self.assertTrue(all(debt == 0 for debt in debts[2:]))
        # the same debt as the model property shows everywhere else
        self.assertEqual(debts[0], self.customer.get_total_debt)

    def test_customer_search_query_count_does_not_grow_with_results(self):
        def count_queries():
            with CaptureQueriesContext(connection) as queries:
                rows = self.search(search="Nplus")
            return len(rows), len(queries.captured_queries)

        first = core_models.Customer.objects.create(first_name="Nplus", last_name="0")
        core_models.CustomerDebt.objects.create(customer=first, total_debt=Decimal("100"))
        one = count_queries()
        for i in range(1, 20):
            customer = core_models.Customer.objects.create(first_name="Nplus", last_name=str(i))
            core_models.CustomerDebt.objects.create(customer=customer, total_debt=Decimal(i))
        twenty = count_queries()

        self.assertEqual((one[0], twenty[0]), (1, 20))
        self.assertEqual(one[1], twenty[1])

    def test_mobile_customer_serializer_still_returns_debt(self):
        # without the list annotation the web serializer falls back to the model property
        data = CustomerSerializer(self.customer).data
        self.assertEqual(Decimal(str(data["get_total_debt"])), Decimal("20000"))
        self.assertIn("Ali Valiyev | 20000", data["name"])
        data = CustomerSerializer(self.phone_customer).data
        self.assertEqual(data["get_total_debt"], 0)
        # the mobile serializer is separate and keeps working
        self.assertEqual(MobileCustomerSerializer(self.customer).data["total_debt"], Decimal("20000.00"))


def project_ui_files(extensions):
    """Our templates and scripts (vendor libraries excluded)."""
    for root_dir in (os.path.join(settings.BASE_DIR, "templates"), os.path.join(settings.BASE_DIR, "static", "js")):
        for root, _dirs, files in os.walk(root_dir):
            for name in files:
                if name.endswith(extensions):
                    yield os.path.join(root, name)


class NoNativeDialogsTests(SimpleTestCase):
    """Browser popups (alert, confirm, prompt, validation bubbles) are replaced by the DaisyUI UI."""
    NATIVE_CALL = re.compile(r"(?<![\w.$])(?:window\.)?(alert|confirm|prompt)\s*\(")

    def test_no_native_dialogs_in_ui(self):
        hits = []
        for path in project_ui_files((".html", ".js")):
            with open(path, encoding="utf-8") as handle:
                for number, line in enumerate(handle, start=1):
                    if self.NATIVE_CALL.search(line):
                        hits.append(f"{os.path.relpath(path, settings.BASE_DIR)}:{number}: {line.strip()}")
        self.assertEqual(hits, [])

    def test_all_forms_have_novalidate(self):
        missing = []
        for path in project_ui_files((".html",)):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            for match in re.finditer(r"<form\b[^>]*>", text):
                if "novalidate" not in match.group(0):
                    missing.append(f"{os.path.relpath(path, settings.BASE_DIR)}: {match.group(0)}")
        self.assertEqual(missing, [])

    def test_confirm_dialog_is_in_the_base_layout(self):
        with open(os.path.join(settings.BASE_DIR, "templates", "base.html"), encoding="utf-8") as handle:
            self.assertIn("widgets/confirm_dialog.html", handle.read())
        page = self.client.get("/").content.decode()
        self.assertIn('id="confirm-dialog"', page)
