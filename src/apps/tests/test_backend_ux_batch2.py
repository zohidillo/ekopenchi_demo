import os
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase, formset_data


def move_to(order, when):
    """Moves an order (created and completed) and the payment rows it wrote to another moment."""
    doc_models.DocOrder.objects.filter(pk=order.pk).update(added_at=when, completed_at=when)
    core_models.PaymentHistory.objects.filter(doc_order=order).update(added_at=when)


class DashboardTodayTests(WebFixtureTestCase):
    """Item 15: the first dashboard row shows today's numbers."""

    def setUp(self):
        super().setUp()
        # the fixture's orders and payments belong to "long ago", so only this test's rows are "today"
        long_ago = timezone.now() - timedelta(days=400)
        doc_models.DocOrder.objects.update(added_at=long_ago, completed_at=long_ago)
        core_models.PaymentHistory.objects.update(added_at=long_ago)

    def test_dashboard_today_metrics(self):
        yesterday = self.make_order(quantity=1, paid_amount=Decimal("10000"))
        self.complete(yesterday)
        move_to(yesterday, timezone.now() - timedelta(days=1))

        today1 = self.make_order(quantity=2, paid_amount=Decimal("5000"))
        self.complete(today1)
        today2 = self.make_order(quantity=1, paid_amount=Decimal("5000"), warehouse=self.warehouse2)
        self.complete(today2)
        self.make_order(quantity=5)  # a draft of today is not a sale
        # a draft of yesterday completed today is today's sale (the day of completion counts, not of creation)
        drafted = self.make_order(quantity=1, paid_amount=Decimal("2000"), warehouse=self.warehouse2)
        doc_models.DocOrder.objects.filter(pk=drafted.pk).update(added_at=timezone.now() - timedelta(days=1))
        self.complete(drafted)

        # a later payment for an old order, received today
        core_models.PaymentHistory.objects.create(
            customer=self.customer, doc_order=self.completed_order, amount=Decimal("1500"),
            payment_type="payment", created_by=self.user)

        # an overdue debt: due yesterday, not paid in full
        doc_models.DocOrder.objects.filter(pk=today1.pk).update(
            due_date=timezone.localdate() - timedelta(days=1))
        # a due date in the future is not overdue
        doc_models.DocOrder.objects.filter(pk=self.completed_order.pk).update(
            due_date=timezone.localdate() + timedelta(days=3))

        doc_models.Warehouse.objects.filter(pk=self.warehouse2.pk).update(quantity=5)

        context = self.client.get("/home").context
        self.assertEqual(context["today_orders"], 3)
        self.assertEqual(context["today_sold_sum"], "30,000.00")  # 2 x 10 000 + 1 x 5 000 + 1 x 5 000 (drafted)
        self.assertEqual(context["today_paid_sum"], "13,500.00")  # 5 000 + 5 000 + 2 000 at the sales + 1 500 later
        self.assertEqual(context["overdue_orders_count"], 1)
        self.assertEqual(context["low_stock_count"], 1)

        page = self.client.get("/home").content.decode()
        self.assertIn("Bugungi savdo", page)
        self.assertIn("payment_status=overdue", page)
        self.assertIn("max_quantity=5", page)

    def test_dashboard_query_count_does_not_grow(self):
        def count_queries():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get("/home").status_code, 200)
            return len(ctx.captured_queries)

        order = self.make_order(quantity=1, paid_amount=Decimal("1000"))
        self.complete(order)
        count_queries()  # warms the sidebar badges' 30 s caches (Telegram requests, site leads)
        one = count_queries()
        for _ in range(9):
            order = self.make_order(quantity=1, paid_amount=Decimal("1000"))
            self.complete(order)
        self.assertEqual(count_queries(), one)


class PaymentFormPrefillTests(WebFixtureTestCase):
    """Item 9: the "To'lov" buttons open the payment form with the customer (and order) already chosen."""

    def test_payment_form_prefilled_from_customer_and_order(self):
        order = self.completed_order
        response = self.client.get(f"/payments/customer/create?customer={self.customer.pk}&order={order.pk}")
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertEqual(form["customer"].value(), self.customer.pk)
        self.assertEqual(form["doc_order"].value(), order.pk)
        page = response.content.decode()
        self.assertIn('value="Ali Valiyev"', page)
        self.assertIn(f'id="initial-doc-order" value="{order.pk}"', page)
        self.assertIn(f'data-debt="{self.customer_debt()}"', page)

        # the order alone is enough: its customer is taken
        form = self.client.get(f"/payments/customer/create?order={order.pk}").context["form"]
        self.assertEqual(form["customer"].value(), self.customer.pk)

    def test_payment_form_ignores_foreign_order(self):
        order = self.completed_order
        cases = [
            f"?customer={self.customer2.pk}&order={order.pk}",  # the order belongs to another customer
            "?customer=999999&order=999999",
            "?customer=abc&order=1;DROP",
            f"?order={self.pending_order.pk}",  # a draft takes no payments
        ]
        for query in cases:
            with self.subTest(query=query):
                response = self.client.get("/payments/customer/create" + query)
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.context["form"]["doc_order"].value())
        # the customer part of a mismatched link is still used
        form = self.client.get("/payments/customer/create" + cases[0]).context["form"]
        self.assertEqual(form["customer"].value(), self.customer2.pk)

    def test_payment_links_carry_customer_id(self):
        pages = {
            f"/document/sales/update/{self.completed_order.pk}":
                f"/payments/customer/create?customer={self.customer.pk}&amp;order={self.completed_order.pk}",
            f"/customers/{self.customer.pk}": f"/payments/customer/create?customer={self.customer.pk}",
            "/customers/list": f"/payments/customer/create?customer={self.customer.pk}",
            "/reports/customer/": f"/payments/customer/create?customer={self.customer.pk}",
        }
        for url, link in pages.items():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn(link, response.content.decode())


class CustomerCreateApiTests(WebFixtureTestCase):
    """Item 8: a customer is added from the sale form without leaving it."""

    url = "/api/customer/create/"

    def test_customer_create_api_creates_and_returns_debt(self):
        response = self.client.post(
            self.url, {"first_name": " Sardor ", "last_name": "Karimov", "phone_number": "+998 90 111 22 33"},
            content_type="application/json")
        self.assertEqual(response.status_code, 201)
        body = response.json()
        customer = core_models.Customer.objects.get(pk=body["id"])
        self.assertEqual(body, {"id": customer.pk, "name": "Sardor Karimov", "phone_number": "+998 90 111 22 33",
                                "debt": 0.0, "existing": False})
        self.assertEqual(customer.first_name, "Sardor")
        self.assertEqual(customer.created_by, self.user)

        # the same phone typed differently does not make a twin: the existing customer comes back with its debt
        count = core_models.Customer.objects.count()
        response = self.client.post(
            self.url, {"first_name": "Boshqa", "phone_number": "998901112233"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], customer.pk)
        self.assertTrue(response.json()["existing"])
        self.assertEqual(core_models.Customer.objects.count(), count)

        self.customer.phone_number = "90-555-44-33"
        self.customer.save()
        body = self.client.post(
            self.url, {"first_name": "X", "phone_number": "90 555 44 33"}, content_type="application/json").json()
        self.assertEqual(body["id"], self.customer.pk)
        self.assertEqual(Decimal(str(body["debt"])), self.customer_debt())

        # without a last name the name has no "None" in it
        body = self.client.post(self.url, {"first_name": "Yolg'iz"}, content_type="application/json").json()
        self.assertEqual(body["name"], "Yolg'iz")

    def test_customer_create_api_validation_errors_shape(self):
        count = core_models.Customer.objects.count()
        response = self.client.post(self.url, {"first_name": "  ", "phone_number": "1" * 30},
                                    content_type="application/json")
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(set(body), {"detail", "fields"})
        self.assertIsInstance(body["detail"], str)
        self.assertEqual(body["fields"]["first_name"], ["Ismni kiriting."])
        self.assertIn("phone_number", body["fields"])
        self.assertEqual(core_models.Customer.objects.count(), count)

    def test_customer_create_api_requires_login(self):
        self.client.logout()
        count = core_models.Customer.objects.count()
        response = self.client.post(self.url, {"first_name": "Mehmon"}, content_type="application/json")
        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(core_models.Customer.objects.count(), count)

    def test_sale_form_has_quick_customer_dialog(self):
        page = self.client.get("/document/sales/create").content.decode()
        self.assertIn('id="quick-customer-dialog"', page)
        self.assertIn('id="quick-customer-open"', page)
        # the dialog is outside the sale form: forms cannot be nested
        self.assertLess(page.index('id="sale-form"'), page.index('id="quick-customer-dialog"'))
        self.assertLess(page.index("</form>", page.index('id="sale-form"')), page.index('id="quick-customer-dialog"'))


class WarehouseListTests(WebFixtureTestCase):
    """Item 6: category and unit columns, name / category / quantity filters, no N+1."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.category2 = core_models.ProductCategory.objects.create(name="Furnitura")
        cls.twin = core_models.Product.objects.create(name="Rama 60", category=cls.category2, measurement=cls.measurement)
        cls.twin_stock = doc_models.Warehouse.objects.create(product=cls.twin, quantity=3, sell_price=Decimal("100"))

    def rows(self, query=""):
        return list(self.client.get("/document/warehouse/list" + query).context["object_list"])

    def test_warehouse_list_shows_category(self):
        page = self.client.get("/document/warehouse/list").content.decode()
        self.assertIn(">Kategoriya<i", page)  # a sortable header
        self.assertIn("<th scope=\"col\">O'lchov</th>", page)
        # two products with the same name are told apart by the category
        self.assertIn(">Profil</td>", page)
        self.assertIn(">Furnitura</td>", page)

    def test_warehouse_filter_by_category_and_name(self):
        self.assertEqual({w.pk for w in self.rows("?search=rama")}, {self.warehouse1.pk, self.twin_stock.pk})
        self.assertEqual(self.rows(f"?search=rama&category={self.category2.pk}"), [self.twin_stock])
        self.assertEqual({w.pk for w in self.rows(f"?category={self.category.pk}")},
                         {self.warehouse1.pk, self.warehouse2.pk})
        self.assertEqual(self.rows("?max_quantity=5"), [self.twin_stock])
        self.assertEqual(self.rows("?min_quantity=3&max_quantity=3"), [self.twin_stock])

    def test_warehouse_list_query_count_stable(self):
        def count_queries():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get("/document/warehouse/list").status_code, 200)
            return len(ctx.captured_queries)

        few = count_queries()
        for index in range(8):
            category = core_models.ProductCategory.objects.create(name=f"Kat {index}")
            product = core_models.Product.objects.create(
                name=f"Mahsulot {index}", category=category,
                measurement=core_models.ProductMeasurement.objects.create(name=f"o'lchov {index}"))
            doc_models.Warehouse.objects.create(product=product, quantity=index, sell_price=Decimal("10"),
                                                modified_by=self.user)
        self.assertEqual(count_queries(), few)


class ListSortingTests(WebFixtureTestCase):
    """Item 13: ?o=<key> sorts on the server, only whitelisted keys, filters and page stay."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for quantity in (1, 7, 4):
            order = cls.make_order(quantity=quantity)
            cls.complete(order)

    def test_sales_list_sorted_by_total_desc(self):
        response = self.client.get("/document/sales/list?o=-total_sum")
        totals = [o.total_sum for o in response.context["object_list"]]
        self.assertEqual(totals, sorted(totals, reverse=True))
        self.assertEqual(totals[0], Decimal("70000.00"))
        ascending = [o.total_sum for o in self.client.get("/document/sales/list?o=total_sum").context["object_list"]]
        self.assertEqual(ascending, sorted(ascending))
        # the "Qarz" column sorts by what is still unpaid
        debts = [o.remaining_balance for o in
                 self.client.get("/document/sales/list?o=-debt_amount").context["object_list"]]
        self.assertEqual(debts, sorted(debts, reverse=True))
        page = response.content.decode()
        self.assertIn('aria-sort="descending"', page)
        self.assertIn('href="?o=total_sum"', page)  # clicking the active column flips the direction

    def test_invalid_ordering_param_is_ignored(self):
        default = [o.pk for o in self.client.get("/document/sales/list").context["object_list"]]
        for value in ("password", "-created_by__password", "customer__phone_number", "--total_sum", "total_sum;"):
            with self.subTest(value=value):
                response = self.client.get("/document/sales/list", {"o": value})
                self.assertEqual(response.status_code, 200)
                self.assertEqual([o.pk for o in response.context["object_list"]], default)
                self.assertNotIn("aria-sort", response.content.decode())
        # every list with sorting answers with a whitelisted key
        for url, key in (("/document/warehouse/list", "-quantity"), ("/customers/list", "-total_debt"),
                         ("/payments/customer/list", "-amount"), ("/payments/manual-debt/list", "amount"),
                         ("/document/purchase/list", "-debt")):
            with self.subTest(url=url):
                response = self.client.get(url, {"o": key})
                self.assertEqual(response.status_code, 200)
                self.assertIn("aria-sort", response.content.decode())

    def test_sorting_keeps_filters_and_page(self):
        for _ in range(16):
            order = self.make_order(quantity=1)
            self.complete(order)
        url = "/document/sales/list?status=completed&o=-total_sum&page=2"
        response = self.client.get(url)
        self.assertEqual(response.context["page_obj"].number, 2)
        objects = list(response.context["object_list"])
        self.assertTrue(objects and all(o.status == "completed" for o in objects))
        first_page = list(self.client.get("/document/sales/list?status=completed&o=-total_sum").context["object_list"])
        self.assertGreaterEqual(first_page[-1].total_sum, objects[0].total_sum)
        page = response.content.decode()
        # header links keep the filter and the page, pagination keeps the sort
        self.assertIn('href="?status=completed&amp;o=total_sum&amp;page=2"', page)
        self.assertIn('href="?status=completed&amp;o=-total_sum&amp;page=1"', page)


class UzbekFieldErrorsTests(WebFixtureTestCase):
    """Item 7: form errors under their fields in Uzbek, one short toast, one JSON error shape."""

    def toasts(self, response):
        from django.contrib.messages import get_messages
        return [str(m) for m in get_messages(response.wsgi_request)]

    def test_form_errors_are_rendered_on_fields_not_in_toast(self):
        from src.apps.core.forms.base import FORM_ERROR_SUMMARY

        cases = [
            ("/payments/customer/create", {"customer": self.customer.pk, "doc_order": self.completed_order.pk,
                                           "amount": "0"}, "Summa 0 dan katta bo&#x27;lishi kerak."),
            ("/document/purchase-return/create", {"doc_purchase": "", "reason": "",
                                                  "form-TOTAL_FORMS": "0", "form-INITIAL_FORMS": "0"},
             "Qaysi sotib olishdan qaytarilishini tanlang."),
            ("/payments/manual-debt/create", {"customer": self.customer.pk, "amount": "abc", "debt_date": "",
                                              "note": ""}, "Summani raqam bilan yozing."),
        ]
        for url, data, field_message in cases:
            with self.subTest(url=url):
                response = self.client.post(url, data)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.toasts(response), [FORM_ERROR_SUMMARY])
                page = response.content.decode()
                self.assertTrue(f'<p class="field-error">{field_message}</p>' in page, f"no field error on {url}")
                self.assertNotIn("errorlist", page)
                self.assertNotIn("This field is required", page)

    def test_api_error_shape_is_uniform(self):
        stock = self.stock(self.warehouse1)
        responses = {
            "customer create": self.client.post("/api/customer/create/", {"first_name": ""},
                                                content_type="application/json"),
            "warehouse price": self.client.post(f"/document/warehouse/update/{self.warehouse1.pk}",
                                                {"sell_price": "-1"}, content_type="application/json"),
            "telegram of a draft": self.client.post(f"/api/sales/send-waybill-telegram/{self.pending_order.pk}"),
            "waybill of a missing order": self.client.get("/api/sales/get-waybill/999999"),
        }
        self.client.logout()
        responses["telegram status, logged out"] = self.client.get("/api/telegram/status/")

        expected_status = {"customer create": 400, "warehouse price": 200, "telegram of a draft": 400,
                           "waybill of a missing order": 404, "telegram status, logged out": (401, 403)}
        for name, response in responses.items():
            with self.subTest(endpoint=name):
                status = expected_status[name]
                self.assertIn(response.status_code, status if isinstance(status, tuple) else (status,))
                body = response.json()
                self.assertIsInstance(body["detail"], str)
                self.assertTrue(body["detail"])
                self.assertIsInstance(body["fields"], dict)
                self.assertNotIn("credentials", body["detail"])  # DRF's English default is replaced
        self.assertEqual(responses["customer create"].json()["fields"], {"first_name": ["Ismni kiriting."]})
        self.assertIn("sell_price", responses["warehouse price"].json()["fields"])
        self.assertFalse(responses["warehouse price"].json()["success"])
        self.assertEqual(self.stock(self.warehouse1), stock)  # nothing else changed
        self.assertEqual(doc_models.Warehouse.objects.get(pk=self.warehouse1.pk).sell_price, Decimal("10000.00"))

    def test_required_field_message_is_uzbek(self):
        from src.apps.core.forms.payments.manual_debt import CustomerManualDebtForm
        from src.apps.core.forms.customers.customer import CustomerForm
        from src.apps.documents.forms.sale.order import DocOrderItemForm
        from src.apps.documents.forms.purchase.doc_purchase import DocPurchaseItemForm
        from src.apps.core.forms.base import REQUIRED, INVALID_NUMBER

        form = CustomerManualDebtForm(data={"customer": self.customer.pk, "amount": "5", "debt_date": "2026-09-01"})
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["note"], ["Izoh majburiy: nima olingani va qayerdan ekanini yozing."])
        form = DocPurchaseItemForm(data={"quantity": "abc", "purchase_price": "1"})
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["quantity"], [INVALID_NUMBER])
        form = DocPurchaseItemForm(data={"purchase_price": "1"})
        self.assertEqual(form.errors["quantity"], [REQUIRED])
        self.assertEqual(REQUIRED, "Bu maydonni to'ldiring.")
        form = CustomerForm(data={"first_name": "Ali", "phone_number": "9" * 21})
        self.assertEqual(form.errors["phone_number"], ["Ko'pi bilan 20 ta belgi bo'lishi kerak (hozir 21 ta)."])
        form = DocOrderItemForm(data={"product": "999999", "quantity": "1"})
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["product"], ["Ro'yxatdagi qiymatlardan birini tanlang."])
        form = CustomerForm(data={"first_name": "A" * 101})
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["first_name"], ["Ko'pi bilan 100 ta belgi bo'lishi kerak (hozir 101 ta)."])
        # a message the form sets itself stays
        form = CustomerForm(data={})
        self.assertEqual(form.errors["first_name"], ["Ismni kiriting."])


class OneStepReturnTests(WebFixtureTestCase):
    """Item 4: a return is completed on the create page with the same service as the two-step path."""

    def sold_order(self, quantity=4, paid=Decimal("15000")):
        order = self.make_order(quantity=quantity, paid_amount=paid)
        self.complete(order)
        return order

    def post_create(self, order, status, quantity="3"):
        return self.client.post("/document/sales-return/create", {
            "waybill_number": order.waybill_number, "reason": "Nuqson", "status": status,
            **formset_data([{"product": self.warehouse1.pk, "quantity": quantity}]),
        })

    def snapshot(self, order):
        order.refresh_from_db()
        return {
            "stock": self.stock(self.warehouse1),
            "debt": self.customer_debt(),
            "order": (order.total_sum, order.paid_amount, order.debt_amount, order.items.get().quantity),
            "payments": list(core_models.PaymentHistory.objects.filter(doc_order=order).order_by("id")
                             .values_list("amount", "payment_type", "source")),
        }

    def changes(self, order, act):
        before = self.snapshot(order)
        act()
        after = self.snapshot(order)
        return {
            "stock": after["stock"] - before["stock"],
            "debt": after["debt"] - before["debt"],
            "order": after["order"],
            "payments": after["payments"],
        }

    def test_return_completed_directly_from_create_restores_stock_and_debt(self):
        two_step_order, one_step_order = self.sold_order(), self.sold_order()

        def two_steps():
            response = self.post_create(two_step_order, "pending")
            draft = doc_models.DocOrderReturn.objects.order_by("-id").first()
            self.assertRedirects(response, f"/document/sales-return/update/{draft.pk}", fetch_redirect_response=False)
            self.assertFalse(draft.returned)
            item = draft.items.get()
            self.client.post(f"/document/sales-return/update/{draft.pk}", {
                "waybill_number": two_step_order.waybill_number, "doc_order": two_step_order.pk,
                "reason": "Nuqson", "status": "completed",
                **formset_data([{"id": item.pk, "product": self.warehouse1.pk, "quantity": "3"}], initial=1),
            })

        def one_step():
            response = self.post_create(one_step_order, "completed")
            done = doc_models.DocOrderReturn.objects.order_by("-id").first()
            self.assertRedirects(response, f"/document/sales-return/update/{done.pk}", fetch_redirect_response=False)

        two = self.changes(two_step_order, two_steps)
        one = self.changes(one_step_order, one_step)

        self.assertEqual(one, two)
        self.assertEqual(one["stock"], Decimal("3"))
        self.assertEqual(one["debt"], Decimal("-25000.00"))  # the whole unpaid part: 40 000 - 15 000
        for order in (two_step_order, one_step_order):
            ret = doc_models.DocOrderReturn.objects.get(doc_order=order)
            self.assertTrue(ret.returned)
            self.assertEqual(ret.status, "completed")
            self.assertEqual(ret.total_sum, Decimal("30000.00"))
            self.assertEqual(ret.return_amount, Decimal("5000.00"))
            self.assertEqual(ret.modified_by, self.user)

    def test_return_create_error_keeps_lines(self):
        order = self.sold_order()
        stock, debt = self.stock(self.warehouse1), self.customer_debt()
        returns = doc_models.DocOrderReturn.objects.count()

        response = self.post_create(order, "completed", quantity="9")  # 4 were sold

        self.assertEqual(response.status_code, 200)
        form = response.context["formset"].forms[0]
        self.assertEqual(form.errors["quantity"], ["Qaytarilgan miqdor sotilgan miqdordan ko'p bo'lishi mumkin emas."])
        page = response.content.decode()
        self.assertIn(f'value="{order.waybill_number}"', page)
        self.assertIn('value="9"', page)
        self.assertIn('id="complete-return"', page)
        self.assertEqual(doc_models.DocOrderReturn.objects.count(), returns)
        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertEqual(self.customer_debt(), debt)

    def test_complete_order_return_is_idempotent(self):
        from src.services.order_return import complete_order_return

        order = self.sold_order()
        self.post_create(order, "completed")
        ret = doc_models.DocOrderReturn.objects.get(doc_order=order)
        state = self.snapshot(order)
        again = complete_order_return(ret, self.user)
        self.assertTrue(again.returned)
        self.assertEqual(self.snapshot(order), state)
        # the update page refuses to change a completed return
        response = self.client.post(f"/document/sales-return/update/{ret.pk}", {
            "waybill_number": order.waybill_number, "reason": "x", "status": "completed",
            **formset_data([{"id": ret.items.get().pk, "product": self.warehouse1.pk, "quantity": "1"}], initial=1),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.snapshot(order), state)

    def test_create_page_offers_complete_and_draft(self):
        page = self.client.get("/document/sales-return/create").content.decode()
        self.assertIn('name="status" value="completed"', page)
        self.assertIn("Qoralama sifatida saqlash", page)
        self.assertNotIn('<input type="hidden" name="status" value="pending">', page)
        # the order money for "Haridorga pul qaytariladi" comes from the sales API by waybill
        body = self.client.get("/api/sales/list/", {"waybill": self.completed_order.waybill_number}).json()
        self.assertEqual([row["id"] for row in body], [self.completed_order.pk])
        self.assertEqual(Decimal(str(body[0]["remaining_balances"])), self.completed_order.remaining_balance)
        self.assertEqual(self.client.get("/api/sales/list/", {"waybill": self.pending_order.waybill_number}).json(), [])


class SmallFixesTests(WebFixtureTestCase):
    """Items 10, 11, 16, 17, 18."""

    def test_top_customers_sorted_by_amount(self):
        big = core_models.Customer.objects.create(first_name="Zafar", last_name="Katta")
        self.complete(self.make_order(quantity=9, customer=big))
        small = core_models.Customer.objects.create(first_name="Aziz", last_name="Kichik")
        self.complete(self.make_order(quantity=1, customer=small, warehouse=self.warehouse2))
        rows = self.client.get("/api/report/customer/top/").json()
        sums = [Decimal(str(row["total_sum"])) for row in rows]
        self.assertEqual(sums, sorted(sums, reverse=True))
        self.assertEqual(rows[0]["full_name"], "Zafar Katta")
        self.assertEqual(rows[-1]["full_name"], "Aziz Kichik")

    def test_login_error_message_is_uzbek(self):
        from django.contrib.messages import get_messages

        self.client.logout()
        response = self.client.post("/", {"username": "web_admin", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([str(m) for m in get_messages(response.wsgi_request)], ["Login yoki parol noto'g'ri"])
        self.assertIn("Login yoki parol noto&#x27;g&#x27;ri", response.content.decode())
        self.assertNotIn("Invalid", response.content.decode())

        response = self.client.post("/", {"username": "web_admin", "password": "pass12345"})
        self.assertRedirects(response, "/home", fetch_redirect_response=False)
        self.assertEqual(list(get_messages(response.wsgi_request)), [])  # no "logged in" toast

    def test_user_str_without_role(self):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        self.assertEqual(str(User(username="kassir")), "kassir")
        self.assertEqual(str(User(username="kassir", first_name="Ali", last_name="Valiyev")), "Ali Valiyev")
        self.assertEqual(str(User(username="kassir", role="seller")), "kassir (sotuvchi)")
        self.assertEqual(str(User(username="boss", first_name="Olim", role="admin")), "Olim (admin)")
        page = self.client.get("/document/sales/list").content.decode()
        self.assertNotIn(" - None", page)

    def test_text_typos_fixed(self):
        order = self.completed_order
        self.assertEqual(order.get_payment_method, "Naqd pul")
        self.assertEqual(order.get_status, "Sotilgan")
        self.assertEqual(dict(core_models.CONSTANTS.DOC_ORDER_STATUS.CHOICES)["completed"], "Sotilgan")
        self.assertEqual(dict(core_models.CONSTANTS.DOC_ORDER_PAYMENT_METHOD.CHOICES)["cash"], "Naqd pul")
        order.payment_status = "overdue"
        self.assertEqual(order.get_payment_status, "Muddati o'tgan")
        # stored values stay the same, only the labels changed
        self.assertEqual(core_models.CONSTANTS.DOC_ORDER_STATUS.completed, "completed")
        self.assertEqual(core_models.CONSTANTS.DOC_ORDER_PAYMENT_METHOD.cash, "cash")

    def test_widgets_have_no_bootstrap_margins(self):
        import pathlib

        leftovers = [str(p) for p in pathlib.Path("src").rglob("*.py")
                     if "migrations" not in p.parts and "tests" not in p.parts and "mb-3" in p.read_text()]
        self.assertEqual(leftovers, [])


class WaybillInBackgroundTests(WebFixtureTestCase):
    """Item 20: the waybill PDF is built after the sale is committed; the button reuses it while it is current."""

    def setUp(self):
        super().setUp()
        import tempfile
        from django.test import override_settings

        self.media = tempfile.mkdtemp(prefix="waybill_test_")
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        import shutil

        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)
        super().tearDown()

    def sell(self):
        from unittest import mock

        with mock.patch("src.services.waybill._run_in_background", side_effect=lambda job: job()), \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/document/sales/create", {
                "customer": self.customer.pk, "status": "completed", "payment_method": "cash", "paid_amount": "0",
                **formset_data([{"product": self.warehouse1.pk, "quantity": "1"}]),
            })
        order = doc_models.DocOrder.objects.order_by("-id").first()
        self.assertRedirects(response, f"/document/sales/update/{order.pk}", fetch_redirect_response=False)
        return order

    def test_waybill_is_ready_after_completion(self):
        from unittest import mock
        from src.services.waybill import waybill_file_path

        order = self.sell()
        order.refresh_from_db()
        self.assertTrue(order.waybill_path)
        path = waybill_file_path(order.waybill_path)
        self.assertGreater(os.path.getsize(path), 1000)
        self.assertFalse([name for name in os.listdir(os.path.dirname(path)) if name.endswith(".tmp")])

        # the button reuses it: no second build while nothing changed
        with mock.patch("src.services.waybill.generate_pdf") as build:
            response = self.client.get(f"/api/sales/get-waybill/{order.pk}")
        self.assertEqual(response.json(), {"waybill_path": order.waybill_path})
        build.assert_not_called()

        # a payment changes what the PDF prints: the next click builds it again
        self.client.post("/payments/customer/create", {
            "customer": self.customer.pk, "doc_order": order.pk, "amount": "4000"})
        with mock.patch("src.services.waybill.generate_pdf", return_value=order.waybill_path) as build:
            self.client.get(f"/api/sales/get-waybill/{order.pk}")
        build.assert_called_once()

    def test_waybill_endpoint_still_builds_when_missing(self):
        from src.services.waybill import waybill_file_path

        order = self.completed_order  # completed in the fixture, never built
        self.assertFalse(order.waybill_path)
        response = self.client.get(f"/api/sales/get-waybill/{order.pk}")
        self.assertEqual(response.status_code, 200)
        url = response.json()["waybill_path"]
        self.assertTrue(os.path.isfile(waybill_file_path(url)))
        # a deleted file is built again
        os.remove(waybill_file_path(url))
        response = self.client.get(f"/api/sales/get-waybill/{order.pk}")
        self.assertTrue(os.path.isfile(waybill_file_path(response.json()["waybill_path"])))

    def test_background_failure_does_not_break_completion(self):
        from unittest import mock

        with mock.patch("src.services.waybill.generate_pdf", side_effect=RuntimeError("weasyprint yiqildi")), \
                self.assertLogs("src.services.waybill", level="WARNING") as logs:
            order = self.sell()
        order.refresh_from_db()
        self.assertTrue(order.is_completed)
        self.assertFalse(order.waybill_path)
        self.assertIn("fonda tayyorlab bo'lmadi", logs.output[0])
        # the button still builds it on demand
        self.assertEqual(self.client.get(f"/api/sales/get-waybill/{order.pk}").status_code, 200)

    def test_customer_without_debt_row_gets_a_waybill(self):
        customer = core_models.Customer.objects.create(first_name="Naqd", last_name="Mijoz")
        order = self.make_order(quantity=1, paid_amount=Decimal("10000"), customer=customer)
        self.complete(order)
        # a signal creates the row for new customers; customers from the old database may have none
        core_models.CustomerDebt.objects.filter(customer=customer).delete()
        self.assertEqual(self.client.get(f"/api/sales/get-waybill/{order.pk}").status_code, 200)


class TemplateRulesTests(WebFixtureTestCase):
    def test_templates_have_no_django_comments(self):
        import pathlib

        found = [str(p) for p in pathlib.Path("templates").rglob("*.html")
                 if "{#" in p.read_text(encoding="utf-8") or "{% comment" in p.read_text(encoding="utf-8")]
        self.assertEqual(found, [])


class Batch2FollowupTests(WebFixtureTestCase):
    def test_today_paid_counts_a_sale_payment_once(self):
        long_ago = timezone.now() - timedelta(days=400)
        doc_models.DocOrder.objects.update(added_at=long_ago, completed_at=long_ago)
        core_models.PaymentHistory.objects.update(added_at=long_ago)

        order = self.make_order(quantity=50, paid_amount=Decimal("500000"))  # 50 x 10 000 = 500 000, paid in full
        self.complete(order)
        # complete_order wrote the paid part to PaymentHistory, and DocOrder.paid_amount holds it too
        self.assertEqual(order.paid_amount, Decimal("500000"))
        self.assertEqual(core_models.PaymentHistory.objects.filter(doc_order=order, source="sale", payment_type="payment")
                         .values_list("amount", flat=True).get(), Decimal("500000"))

        context = self.client.get("/home").context
        self.assertEqual(context["today_paid_sum"], "500,000.00")
        self.assertEqual(context["today_sold_sum"], "500,000.00")

    def test_warehouse_price_update_requires_csrf_token(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        url = f"/document/warehouse/update/{self.warehouse1.pk}"

        response = client.post(url, {"sell_price": "12345"}, content_type="application/json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.warehouse1.__class__.objects.get(pk=self.warehouse1.pk).sell_price, Decimal("10000.00"))

        page = client.get("/document/warehouse/list")  # the page renders the token and sets the cookie
        self.assertIn('name="csrfmiddlewaretoken"', page.content.decode())
        token = client.cookies["csrftoken"].value
        response = client.post(url, {"sell_price": "12345"}, content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(doc_models.Warehouse.objects.get(pk=self.warehouse1.pk).sell_price, Decimal("12345"))

    def test_top_customers_grouped_by_customer_not_name(self):
        twin1 = core_models.Customer.objects.create(first_name="Aziz", last_name="Karimov")
        twin2 = core_models.Customer.objects.create(first_name="Aziz", last_name="Karimov")
        self.complete(self.make_order(quantity=2, customer=twin1))
        self.complete(self.make_order(quantity=5, customer=twin2))

        rows = [r for r in self.client.get("/api/report/customer/top/").json() if r["full_name"] == "Aziz Karimov"]
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["doc_order__customer_id"]: Decimal(str(r["total_sum"])) for r in rows},
                         {twin1.pk: Decimal("20000.00"), twin2.pk: Decimal("50000.00")})
        # the report page table groups the same way
        page_rows = [r for r in self.client.get("/reports/customer/").context["top_customers"]
                     if r["full_name"] == "Aziz Karimov"]
        self.assertEqual(len(page_rows), 2)
