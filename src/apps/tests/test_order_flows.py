from decimal import Decimal

from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase, formset_data, shown_text
from src.services.doc_order_service import DocOrderService


def messages_of(response):
    """All messages waiting for the user, including unread ones from earlier requests."""
    return " | ".join(str(message) for message in get_messages(response.wsgi_request))


class CompleteOrderServiceTests(WebFixtureTestCase):
    def test_complete_order_decreases_stock(self):
        before = self.stock(self.warehouse1)
        order = self.make_order(quantity=5)

        self.complete(order)

        self.assertTrue(order.is_completed)
        self.assertEqual(self.stock(self.warehouse1), before - 5)

    def test_complete_order_with_insufficient_stock_fails_and_changes_nothing(self):
        before_stock = self.stock(self.warehouse1)
        before_debt = self.customer_debt()
        before_payments = core_models.PaymentHistory.objects.count()
        order = self.make_order(quantity=before_stock + 1)
        order.status = "completed"
        order.save()

        with self.assertRaises(ValidationError):
            DocOrderService.complete_order(order)

        order.refresh_from_db()
        self.assertFalse(order.is_completed)
        self.assertEqual(self.stock(self.warehouse1), before_stock)
        self.assertEqual(self.customer_debt(), before_debt)
        self.assertEqual(core_models.PaymentHistory.objects.count(), before_payments)

    def test_complete_order_sets_debt_amount(self):
        before_debt = self.customer_debt()
        order = self.make_order(quantity=2, paid_amount=Decimal("5000.00"))

        self.complete(order)

        self.assertEqual(order.total_sum, Decimal("20000.00"))
        self.assertEqual(order.debt_amount, Decimal("15000.00"))
        self.assertEqual(self.customer_debt(), before_debt + Decimal("15000.00"))

    def test_complete_order_fully_paid_has_zero_debt_amount(self):
        before_debt = self.customer_debt()
        order = self.make_order(quantity=2, paid_amount=Decimal("20000.00"))

        self.complete(order)

        self.assertEqual(order.debt_amount, Decimal("0.00"))
        self.assertEqual(self.customer_debt(), before_debt)

    def test_complete_order_twice_is_idempotent(self):
        order = self.make_order(quantity=4)
        self.complete(order)
        stock = self.stock(self.warehouse1)
        debt = self.customer_debt()

        DocOrderService.complete_order(order)

        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertEqual(self.customer_debt(), debt)


class OrderFormTests(WebFixtureTestCase):
    def order_post_data(self, order, rows, initial, status="pending", paid_amount="0"):
        return {
            "customer": order.customer_id,
            "status": status,
            "payment_method": "cash",
            "paid_amount": paid_amount,
            "due_date": "",
            **formset_data(rows, initial=initial),
        }

    def test_create_order_saves_rows(self):
        response = self.client.post("/document/sales/create", {
            "customer": self.customer.pk,
            "payment_method": "cash",
            **formset_data([
                {"product": self.warehouse1.pk, "quantity": "2"},
                {"product": self.warehouse2.pk, "quantity": "1"},
            ]),
        })

        order = doc_models.DocOrder.objects.order_by("-id").first()
        self.assertRedirects(response, f"/document/sales/update/{order.pk}", fetch_redirect_response=False)
        self.assertEqual(order.status, "pending")
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.total_sum, Decimal("25000.00"))
        self.assertEqual(order.created_by, self.user)

    def test_create_order_skips_row_marked_for_delete(self):
        self.client.post("/document/sales/create", {
            "customer": self.customer.pk,
            "payment_method": "cash",
            **formset_data([
                {"product": self.warehouse1.pk, "quantity": "2"},
                {"product": self.warehouse2.pk, "quantity": "1", "DELETE": "on"},
            ]),
        })

        order = doc_models.DocOrder.objects.order_by("-id").first()
        self.assertEqual(list(order.items.values_list("product_id", flat=True)), [self.warehouse1.pk])
        self.assertEqual(order.total_sum, Decimal("20000.00"))

    def test_pending_order_can_be_completed_from_the_form(self):
        before = self.stock(self.warehouse1)
        rows = [{"id": self.pending_item.pk, "product": self.warehouse1.pk, "quantity": "2"}]

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, rows, initial=1, status="completed", paid_amount="5000"))

        self.assertRedirects(response, f"/document/sales/update/{self.pending_order.pk}",
                             fetch_redirect_response=False)
        self.pending_order.refresh_from_db()
        self.assertTrue(self.pending_order.is_completed)
        self.assertEqual(self.pending_order.debt_amount, Decimal("15000.00"))
        self.assertEqual(self.stock(self.warehouse1), before - 2)

    def test_completed_sale_redirects_to_receipt_page(self):
        response = self.client.post("/document/sales/create", {
            "customer": self.customer.pk,
            "status": "completed",
            "payment_method": "cash",
            "paid_amount": "5000",
            **formset_data([{"product": self.warehouse1.pk, "quantity": "1"}]),
        })

        order = doc_models.DocOrder.objects.order_by("-id").first()
        self.assertTrue(order.is_completed)
        self.assertRedirects(response, f"/document/sales/update/{order.pk}", fetch_redirect_response=False)
        self.assertIn("Sotuv yakunlandi", messages_of(response))

        # the receipt page already has the next actions: waybill PDF and Telegram
        page = self.client.get(response.headers["Location"]).content.decode()
        self.assertIn('class="download-waybill', page)
        self.assertIn('class="js-send-telegram', page)
        self.assertIn(order.waybill_number, page)

    def test_post_to_completed_order_is_blocked(self):
        stock = self.stock(self.warehouse1)
        debt = self.customer_debt()
        rows = [{"id": self.completed_item.pk, "product": self.warehouse1.pk, "quantity": "50"}]

        response = self.client.post(
            f"/document/sales/update/{self.completed_order.pk}",
            self.order_post_data(self.completed_order, rows, initial=1, status="completed", paid_amount="0"))

        self.assertRedirects(
            response, f"/document/sales/update/{self.completed_order.pk}", fetch_redirect_response=False)
        self.assertIn("Yakunlangan buyurtmani tahrirlab bo'lmaydi", messages_of(response))
        self.completed_item.refresh_from_db()
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_item.quantity, Decimal("3.00"))
        self.assertEqual(self.completed_order.paid_amount, Decimal("10000.00"))
        self.assertEqual(self.completed_order.total_sum, Decimal("30000.00"))
        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertEqual(self.customer_debt(), debt)

    def test_deleting_row_in_pending_order_removes_item(self):
        second_item = doc_models.DocOrderItem.objects.create(
            doc_order=self.pending_order, product=self.warehouse2, quantity=4)
        self.pending_order.calculate_total_sum()
        rows = [
            {"id": self.pending_item.pk, "product": self.warehouse1.pk, "quantity": "2"},
            {"id": second_item.pk, "product": self.warehouse2.pk, "quantity": "4", "DELETE": "on"},
        ]

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, rows, initial=2))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(doc_models.DocOrderItem.objects.filter(pk=second_item.pk).exists())
        self.pending_order.refresh_from_db()
        self.assertEqual(self.pending_order.items.count(), 1)
        self.assertEqual(self.pending_order.total_sum, Decimal("20000.00"))

    def test_delete_cannot_touch_rows_of_another_order(self):
        rows = [{"id": self.completed_item.pk, "product": self.warehouse1.pk, "quantity": "3", "DELETE": "on"}]

        self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, rows, initial=1))

        self.assertTrue(doc_models.DocOrderItem.objects.filter(pk=self.completed_item.pk).exists())

    def test_completing_with_insufficient_stock_shows_error_and_keeps_order_pending(self):
        stock = self.stock(self.warehouse1)
        doc_models.Warehouse.objects.filter(pk=self.warehouse1.pk).update(quantity=1)
        rows = [{"id": self.pending_item.pk, "product": self.warehouse1.pk, "quantity": "2"}]

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, rows, initial=1, status="completed"))

        # BUG-C: the same page comes back with the typed lines and the error under the quantity
        self.assertEqual(response.status_code, 200)
        self.assertIn("Buyurtmani yakunlab bo'lmadi", messages_of(response))
        self.assertIn("Omborda yetarli emas", response.context["formset"].forms[0].errors["quantity"][0])
        self.pending_order.refresh_from_db()
        self.assertEqual(self.pending_order.status, "pending")
        self.assertFalse(self.pending_order.is_completed)
        self.assertEqual(self.stock(self.warehouse1), 1)
        self.assertNotEqual(stock, 1)

    def test_empty_paid_amount_does_not_crash(self):
        rows = [{"id": self.pending_item.pk, "product": self.warehouse1.pk, "quantity": "2"}]

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, rows, initial=1, paid_amount=""))

        self.assertEqual(response.status_code, 302)
        self.pending_order.refresh_from_db()
        self.assertEqual(self.pending_order.paid_amount, Decimal("0.00"))


class OrderReturnTests(WebFixtureTestCase):
    def create_return(self, order, warehouse, quantity):
        response = self.client.post("/document/sales-return/create", {
            "waybill_number": order.waybill_number,
            "reason": "Nuqson",
            **formset_data([{"product": warehouse.pk, "quantity": str(quantity)}]),
        })
        return_order = doc_models.DocOrderReturn.objects.order_by("-id").first()
        self.assertRedirects(
            response, f"/document/sales-return/update/{return_order.pk}", fetch_redirect_response=False)
        self.assertEqual(return_order.doc_order, order)
        return return_order

    def complete_return(self, return_order):
        item = return_order.items.get()
        return self.client.post(f"/document/sales-return/update/{return_order.pk}", {
            "waybill_number": return_order.doc_order.waybill_number,
            "doc_order": return_order.doc_order_id,
            "reason": "Nuqson",
            "status": "completed",
            **formset_data(
                [{"id": item.pk, "product": item.product_id, "quantity": str(item.quantity)}], initial=1),
        })

    def test_return_of_fully_paid_order_without_customer_debt_does_not_crash(self):
        order = self.make_order(quantity=2, paid_amount=Decimal("20000.00"))
        self.complete(order)
        core_models.CustomerDebt.objects.filter(customer=self.customer).delete()
        payments = core_models.PaymentHistory.objects.count()
        return_order = self.create_return(order, self.warehouse1, 1)

        response = self.complete_return(return_order)

        self.assertEqual(response.status_code, 302)
        return_order.refresh_from_db()
        self.assertTrue(return_order.returned)
        self.assertEqual(return_order.return_amount, Decimal("10000.00"))
        self.assertEqual(core_models.PaymentHistory.objects.count(), payments)
        self.assertFalse(core_models.CustomerDebt.objects.filter(customer=self.customer).exists())

    def test_return_restores_warehouse_stock(self):
        order = self.make_order(quantity=5)
        self.complete(order)
        stock = self.stock(self.warehouse1)
        debt = self.customer_debt()
        return_order = self.create_return(order, self.warehouse1, 2)

        self.complete_return(return_order)

        self.assertEqual(self.stock(self.warehouse1), stock + 2)
        self.assertEqual(order.items.get().quantity, Decimal("3.00"))
        self.assertEqual(self.customer_debt(), debt - Decimal("20000.00"))
        order.refresh_from_db()
        self.assertEqual(order.total_sum, Decimal("30000.00"))

    def test_return_more_than_sold_is_rejected(self):
        order = self.make_order(quantity=2)
        self.complete(order)
        stock = self.stock(self.warehouse1)
        debt = self.customer_debt()
        return_order = self.create_return(order, self.warehouse1, 3)

        response = self.complete_return(return_order)

        # BUG-C: the same page comes back, the error sits under the quantity of that line
        self.assertEqual(response.status_code, 200)
        self.assertIn("sotilgan miqdordan ko'p", messages_of(response))
        self.assertIn("sotilgan miqdordan ko'p", response.context["formset"].forms[0].errors["quantity"][0])
        return_order.refresh_from_db()
        self.assertFalse(return_order.returned)
        self.assertEqual(return_order.status, "pending")
        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertEqual(self.customer_debt(), debt)
        self.assertEqual(order.items.get().quantity, Decimal("2.00"))

    def test_return_of_product_that_was_not_sold_is_rejected(self):
        order = self.make_order(quantity=2)
        self.complete(order)
        stock = self.stock(self.warehouse2)
        returns_before = doc_models.DocOrderReturn.objects.count()

        response = self.client.post("/document/sales-return/create", {
            "waybill_number": order.waybill_number,
            "reason": "Nuqson",
            **formset_data([{"product": self.warehouse2.pk, "quantity": "1"}]),
        })

        self.assertIn("buyurtmada yo'q", messages_of(response))
        self.assertEqual(doc_models.DocOrderReturn.objects.count(), returns_before)
        self.assertEqual(self.stock(self.warehouse2), stock)

    def test_return_for_pending_order_is_rejected(self):
        stock = self.stock(self.warehouse1)
        return_order = self.create_return(self.pending_order, self.warehouse1, 1)

        response = self.complete_return(return_order)

        self.assertIn("Yakunlanmagan buyurtma", messages_of(response))
        self.assertEqual(self.stock(self.warehouse1), stock)

    def test_post_to_processed_return_is_blocked(self):
        order = self.make_order(quantity=5)
        self.complete(order)
        return_order = self.create_return(order, self.warehouse1, 2)
        self.complete_return(return_order)
        stock = self.stock(self.warehouse1)

        response = self.complete_return(return_order)

        self.assertIn("Yakunlangan qaytarish hujjatini", messages_of(response))
        self.assertEqual(self.stock(self.warehouse1), stock)


class WaybillTests(WebFixtureTestCase):
    def test_waybill_generation_with_null_previous_waybill(self):
        doc_models.DocOrder.objects.filter(pk=self.completed_order.pk).update(waybill_number=None)

        order = doc_models.DocOrder.objects.create(customer=self.customer)

        self.assertRegex(order.waybill_number, r"^YX-\d{4,}$")

    def test_waybill_generation_with_malformed_previous_waybill(self):
        doc_models.DocOrder.objects.update(waybill_number="YX-abc")

        order = doc_models.DocOrder.objects.create(customer=self.customer)

        self.assertEqual(order.waybill_number, "YX-0001")

    def test_waybill_numbers_grow(self):
        first = doc_models.DocOrder.objects.create(customer=self.customer)
        second = doc_models.DocOrder.objects.create(customer=self.customer)

        self.assertEqual(
            int(second.waybill_number.split("-")[-1]), int(first.waybill_number.split("-")[-1]) + 1)

    def test_check_payment_status_without_due_date(self):
        self.assertIsNone(self.pending_order.due_date)

        self.pending_order.check_payment_status()

        self.assertNotEqual(self.pending_order.payment_status, "overdue")

    def test_waybill_page_without_customer_debt_row(self):
        core_models.CustomerDebt.objects.filter(customer=self.customer).delete()

        response = self.client.get(f"/document/sales/test/waybill/{self.completed_order.pk}")

        self.assertEqual(response.status_code, 200)


class PurchaseFlowTests(WebFixtureTestCase):
    def test_completing_purchase_with_new_row_writes_every_row_to_warehouse(self):
        self.client.post("/document/purchase/create", {
            "supplier": "Zavod 2",
            **formset_data([{"product": self.product1.pk, "quantity": "4", "purchase_price": "7000"}]),
        })
        purchase = doc_models.DocPurchase.objects.order_by("-id").first()
        item = purchase.items.get()
        stock1, stock2 = self.stock(self.warehouse1), self.stock(self.warehouse2)

        response = self.client.post(f"/document/purchase/update/{purchase.pk}", {
            "supplier": "Zavod 2",
            "paid_amount": "0",
            "status": "completed",
            **formset_data([
                {"id": item.pk, "product": self.product1.pk, "quantity": "6", "purchase_price": "7000"},
                {"product": self.product2.pk, "quantity": "3", "purchase_price": "2000"},
            ], initial=1),
        })

        self.assertEqual(response.status_code, 302)
        purchase.refresh_from_db()
        self.assertTrue(purchase.writen_to_warehouse)
        self.assertEqual(purchase.total_purchase_sum, Decimal("48000.00"))
        self.assertEqual(self.stock(self.warehouse1), stock1 + 6)
        self.assertEqual(self.stock(self.warehouse2), stock2 + 3)

    def test_post_to_completed_purchase_is_blocked(self):
        item = self.purchase.items.get()
        stock = self.stock(self.warehouse1)

        response = self.client.post(f"/document/purchase/update/{self.purchase.pk}", {
            "supplier": "Zavod",
            "paid_amount": "0",
            "status": "completed",
            **formset_data(
                [{"id": item.pk, "product": self.product1.pk, "quantity": "99", "purchase_price": "1"}], initial=1),
        })

        self.assertIn("Yakunlangan xaridni tahrirlab bo'lmaydi", messages_of(response))
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("10.00"))
        self.assertEqual(self.stock(self.warehouse1), stock)

    def complete_purchase_return(self, quantity):
        item = self.purchase_return.items.get()
        return self.client.post(f"/document/purchase-return/update/{self.purchase_return.pk}", {
            "reason": "defective",
            "doc_purchase": self.purchase.pk,
            "status": "completed",
            **formset_data([{"id": item.pk, "product": self.product1.pk, "quantity": str(quantity)}], initial=1),
        })

    def test_purchase_return_decreases_stock(self):
        stock = self.stock(self.warehouse1)

        response = self.complete_purchase_return(2)

        self.assertEqual(response.status_code, 302)
        self.purchase_return.refresh_from_db()
        self.assertTrue(self.purchase_return.returned)
        self.assertEqual(self.stock(self.warehouse1), stock - 2)

    def test_purchase_return_more_than_purchased_is_rejected(self):
        stock = self.stock(self.warehouse1)

        response = self.complete_purchase_return(11)

        self.assertIn("sotib olingan miqdordan ko'p", messages_of(response))
        self.purchase_return.refresh_from_db()
        self.assertFalse(self.purchase_return.returned)
        self.assertEqual(self.stock(self.warehouse1), stock)

    def test_purchase_return_without_organization_debt_row_does_not_crash(self):
        core_models.OrganizationDebt.objects.all().delete()

        response = self.complete_purchase_return(1)

        self.assertEqual(response.status_code, 302)
        self.purchase_return.refresh_from_db()
        self.assertTrue(self.purchase_return.returned)


class PaymentAndReportTests(WebFixtureTestCase):
    def test_customer_payment_for_order_reduces_debt(self):
        debt = self.customer_debt()

        response = self.client.post("/payments/customer/create", {
            "customer": self.customer.pk,
            "doc_order": self.completed_order.pk,
            "amount": "5000",
        })

        self.assertRedirects(response, "/payments/customer/list", fetch_redirect_response=False)
        self.assertEqual(self.customer_debt(), debt - Decimal("5000.00"))
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.paid_amount, Decimal("15000.00"))

    def test_customer_payment_without_debt_row_does_not_crash(self):
        core_models.CustomerDebt.objects.filter(customer=self.customer).delete()

        response = self.client.post("/payments/customer/create", {
            "customer": self.customer.pk,
            "amount": "5000",
            "old_debt": "on",
        })

        # no debt row means the old debt is 0, so the payment is refused with a message instead of a 500
        self.assertEqual(response.status_code, 200)
        self.assertIn("Summa qoldiq qarzdan (0) oshmasligi kerak.", shown_text(response))
        self.assertFalse(core_models.PaymentHistory.objects.filter(source="manual", amount=5000).exists())

    def test_organization_payment_reduces_debt(self):
        debt = core_models.OrganizationDebt.objects.get(doc_purchase=self.purchase).debt_amount

        response = self.client.post("/payments/organization/create", {
            "doc_purchase": self.purchase.pk,
            "amount": "10000",
        })

        self.assertRedirects(response, "/payments/organization/list", fetch_redirect_response=False)
        self.assertEqual(
            core_models.OrganizationDebt.objects.get(doc_purchase=self.purchase).debt_amount,
            debt - Decimal("10000.00"))

    def test_customer_report_with_zero_total_debt_does_not_crash(self):
        core_models.CustomerDebt.objects.update(total_debt=0)

        response = self.client.get("/reports/customer/")

        self.assertEqual(response.status_code, 200)

    def test_sales_report_with_zero_sum_order_does_not_crash(self):
        other = core_models.Customer.objects.create(first_name="Bo'sh", last_name="Buyurtma")
        doc_models.DocOrder.objects.create(customer=other)

        response = self.client.get("/reports/sales/")

        self.assertEqual(response.status_code, 200)

    def test_warehouse_price_update_endpoint(self):
        url = f"/document/warehouse/update/{self.warehouse1.pk}"

        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url, {"sell_price": "12345.00"}, content_type="application/json")

        self.assertEqual(response.json(), {"success": True})
        self.warehouse1.refresh_from_db()
        self.assertEqual(self.warehouse1.sell_price, Decimal("12345.00"))
