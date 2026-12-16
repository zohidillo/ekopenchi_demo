from decimal import Decimal

from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase, formset_data, shown_text
from src.services.doc_order_service import DocOrderService


def messages_of(response):
    return " | ".join(str(message) for message in get_messages(response.wsgi_request))


class LogicRulesTestCase(WebFixtureTestCase):
    def set_price(self, warehouse, price):
        doc_models.Warehouse.objects.filter(pk=warehouse.pk).update(sell_price=Decimal(price))

    def order_post_data(self, order, rows, initial, status="pending", paid_amount="0"):
        return {
            "customer": order.customer_id,
            "status": status,
            "payment_method": "cash",
            "paid_amount": paid_amount,
            **formset_data(rows, initial=initial),
        }

    def make_purchase(self, quantity, price, paid_amount="0", product=None):
        purchase = doc_models.DocPurchase.objects.create(supplier="Zavod 2", created_by=self.user)
        doc_models.DocPurchaseItem.objects.create(
            doc_purchase=purchase, product=product or self.product1,
            quantity=Decimal(quantity), purchase_price=Decimal(price))
        purchase.paid_amount = Decimal(paid_amount)
        purchase.status = "completed"
        purchase.save()
        purchase.refresh_from_db()
        return purchase

    def purchase_debt(self, purchase):
        return core_models.OrganizationDebt.objects.get(doc_purchase=purchase).debt_amount


class PriceSnapshotTests(LogicRulesTestCase):
    def test_order_line_keeps_price_after_warehouse_price_change(self):
        item = self.pending_item
        self.set_price(self.warehouse1, "12000.00")

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(
                self.pending_order, [{"id": item.pk, "product": self.warehouse1.pk, "quantity": "4"}], initial=1))

        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.sale_price, Decimal("10000.00"))
        self.assertEqual(item.sale_sum, Decimal("40000.00"))
        self.pending_order.refresh_from_db()
        self.assertEqual(self.pending_order.total_sum, Decimal("40000.00"))

    def test_new_order_line_takes_current_warehouse_price(self):
        self.set_price(self.warehouse1, "12000.00")

        order = self.make_order(quantity=2, warehouse=doc_models.Warehouse.objects.get(pk=self.warehouse1.pk))

        item = order.items.get()
        self.assertEqual(item.sale_price, Decimal("12000.00"))
        self.assertEqual(item.sale_sum, Decimal("24000.00"))

    def test_changing_product_in_pending_line_takes_new_price(self):
        item = self.pending_item
        self.set_price(self.warehouse2, "6500.00")

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(
                self.pending_order, [{"id": item.pk, "product": self.warehouse2.pk, "quantity": "2"}], initial=1))

        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.product_id, self.warehouse2.pk)
        self.assertEqual(item.sale_price, Decimal("6500.00"))
        self.assertEqual(item.sale_sum, Decimal("13000.00"))

    def test_return_refunds_at_sold_price_not_current_price(self):
        order = self.make_order(quantity=4)
        self.complete(order)
        debt = self.customer_debt()
        self.set_price(self.warehouse1, "15000.00")

        response = self.client.post("/document/sales-return/create", {
            "waybill_number": order.waybill_number,
            "reason": "Nuqson",
            **formset_data([{"product": self.warehouse1.pk, "quantity": "1"}]),
        })
        return_order = doc_models.DocOrderReturn.objects.order_by("-id").first()
        self.assertRedirects(
            response, f"/document/sales-return/update/{return_order.pk}", fetch_redirect_response=False)
        return_item = return_order.items.get()
        self.assertEqual(return_item.sold_price, Decimal("10000.00"))
        self.assertEqual(return_order.total_sum, Decimal("10000.00"))

        self.client.post(f"/document/sales-return/update/{return_order.pk}", {
            "waybill_number": order.waybill_number,
            "doc_order": order.pk,
            "reason": "Nuqson",
            "status": "completed",
            **formset_data([{"id": return_item.pk, "product": self.warehouse1.pk, "quantity": "1"}], initial=1),
        })

        return_order.refresh_from_db()
        self.assertTrue(return_order.returned)
        self.assertEqual(self.customer_debt(), debt - Decimal("10000.00"))
        sold_item = order.items.get()
        self.assertEqual(sold_item.sale_price, Decimal("10000.00"))
        self.assertEqual(sold_item.sale_sum, Decimal("30000.00"))


class FractionalQuantityTests(LogicRulesTestCase):
    def test_fractional_purchase_increases_stock_exactly(self):
        stock = self.stock(self.warehouse1)

        self.make_purchase("2.5", "7000.00", paid_amount="17500.00")

        self.assertEqual(self.stock(self.warehouse1), stock + Decimal("2.5"))

    def test_fractional_sale_decreases_stock_exactly(self):
        stock = self.stock(self.warehouse1)
        order = self.make_order(quantity=Decimal("2.5"))

        self.complete(order)

        self.assertTrue(order.is_completed)
        self.assertEqual(order.total_sum, Decimal("25000.00"))
        self.assertEqual(self.stock(self.warehouse1), stock - Decimal("2.5"))

    def test_fractional_return_restores_stock_exactly(self):
        order = self.make_order(quantity=Decimal("2.5"))
        self.complete(order)
        stock = self.stock(self.warehouse1)
        return_order = doc_models.DocOrderReturn.objects.create(
            doc_order=order, reason="Nuqson", created_by=self.user)
        return_item = doc_models.DocOrderReturnItem.objects.create(
            return_order=return_order, product=self.warehouse1, quantity=Decimal("1.25"))

        response = self.client.post(f"/document/sales-return/update/{return_order.pk}", {
            "waybill_number": order.waybill_number,
            "doc_order": order.pk,
            "reason": "Nuqson",
            "status": "completed",
            **formset_data([{"id": return_item.pk, "product": self.warehouse1.pk, "quantity": "1.25"}], initial=1),
        })

        self.assertEqual(response.status_code, 302)
        return_order.refresh_from_db()
        self.assertTrue(return_order.returned)
        self.assertEqual(self.stock(self.warehouse1), stock + Decimal("1.25"))
        self.assertEqual(order.items.get().quantity, Decimal("1.25"))

    def test_stock_cannot_go_negative(self):
        stock = self.stock(self.warehouse1)
        order = self.make_order(quantity=stock + Decimal("0.5"))
        order.status = "completed"
        order.save()

        with self.assertRaises(ValidationError):
            DocOrderService.complete_order(order)
        self.assertEqual(self.stock(self.warehouse1), stock)

        with self.assertRaises(IntegrityError), transaction.atomic():
            doc_models.Warehouse.objects.filter(pk=self.warehouse1.pk).update(quantity=Decimal("-0.5"))


class DebtLimitTests(LogicRulesTestCase):
    def test_customer_debt_above_100_million_is_saved(self):
        self.set_price(self.warehouse1, "60000000.00")
        order = self.make_order(quantity=3, warehouse=doc_models.Warehouse.objects.get(pk=self.warehouse1.pk))
        debt = self.customer_debt()

        self.complete(order)

        self.assertEqual(self.customer_debt(), debt + Decimal("180000000.00"))


class PaymentSourceTests(LogicRulesTestCase):
    def test_auto_sale_payment_rows_have_source_sale(self):
        order = self.make_order(quantity=2, paid_amount=Decimal("5000.00"))

        self.complete(order)

        rows = core_models.PaymentHistory.objects.filter(doc_order=order)
        self.assertEqual(rows.count(), 2)
        self.assertEqual(set(rows.values_list("source", flat=True)), {"sale"})

    def test_auto_payment_row_edit_is_blocked(self):
        auto_row = core_models.PaymentHistory.objects.get(doc_order=self.completed_order, payment_type="debt")
        debt = self.customer_debt()
        url = f"/payments/customer/update/{auto_row.pk}"

        get_response = self.client.get(url)
        post_response = self.client.post(url, {
            "customer": self.customer.pk, "doc_order": self.completed_order.pk, "amount": "1"})

        self.assertRedirects(get_response, "/payments/customer/list", fetch_redirect_response=False)
        self.assertRedirects(post_response, "/payments/customer/list", fetch_redirect_response=False)
        self.assertIn("avtomatik yaratilgan", messages_of(post_response))
        auto_row.refresh_from_db()
        self.assertEqual(auto_row.amount, Decimal("20000.00"))
        self.assertEqual(self.customer_debt(), debt)

    def create_manual_payment(self, amount):
        self.client.post("/payments/customer/create", {
            "customer": self.customer.pk, "doc_order": self.completed_order.pk, "amount": amount})
        return core_models.PaymentHistory.objects.filter(source="manual").order_by("-id").first()

    def test_manual_payment_edit_changes_only_amount(self):
        payment = self.create_manual_payment("5000")
        self.assertEqual(payment.source, "manual")
        debt = self.customer_debt()
        self.completed_order.refresh_from_db()
        paid = self.completed_order.paid_amount

        response = self.client.post(f"/payments/customer/update/{payment.pk}", {
            "customer": self.customer.pk, "doc_order": self.completed_order.pk, "amount": "8000"})

        self.assertRedirects(response, "/payments/customer/list", fetch_redirect_response=False)
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("8000.00"))
        self.assertEqual(self.customer_debt(), debt - Decimal("3000.00"))
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.paid_amount, paid + Decimal("3000.00"))

    def test_manual_debt_row_edit_applies_opposite_sign(self):
        payment = core_models.PaymentHistory.objects.create(
            customer=self.customer, doc_order=self.completed_order, amount=Decimal("1000.00"),
            payment_type="debt", created_by=self.user)
        debt = self.customer_debt()
        self.completed_order.refresh_from_db()
        paid = self.completed_order.paid_amount

        self.client.post(f"/payments/customer/update/{payment.pk}", {"amount": "3000"})

        self.assertEqual(self.customer_debt(), debt + Decimal("2000.00"))
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.paid_amount, paid - Decimal("2000.00"))

    def test_manual_payment_edit_cannot_change_customer(self):
        other = core_models.Customer.objects.create(first_name="Boshqa", last_name="Mijoz", created_by=self.user)
        other_order = self.make_order(quantity=1, customer=other)
        payment = self.create_manual_payment("5000")

        self.client.post(f"/payments/customer/update/{payment.pk}", {
            "customer": other.pk, "doc_order": other_order.pk, "amount": "5000", "old_debt": "on"})

        payment.refresh_from_db()
        self.assertEqual(payment.customer_id, self.customer.pk)
        self.assertEqual(payment.doc_order_id, self.completed_order.pk)
        self.assertFalse(payment.old_debt)

    def test_auto_organization_payment_row_edit_is_blocked(self):
        auto_row = self.auto_organization_payment
        self.assertEqual(auto_row.source, "purchase")

        response = self.client.post(f"/payments/organization/update/{auto_row.pk}", {
            "doc_purchase": self.purchase.pk, "amount": "1"})

        self.assertRedirects(response, "/payments/organization/list", fetch_redirect_response=False)
        self.assertIn("avtomatik yaratilgan", messages_of(response))
        amount = auto_row.amount
        auto_row.refresh_from_db()
        self.assertEqual(auto_row.amount, amount)


class OrganizationDebtPerPurchaseTests(LogicRulesTestCase):
    def test_organization_payment_reduces_only_its_purchase_debt(self):
        other = self.make_purchase("4", "5000.00", paid_amount="0")
        first_debt = self.purchase_debt(self.purchase)
        self.assertEqual(first_debt, Decimal("50000.00"))
        self.assertEqual(self.purchase_debt(other), Decimal("20000.00"))

        response = self.client.post("/payments/organization/create", {
            "doc_purchase": other.pk, "amount": "7000"})

        self.assertRedirects(response, "/payments/organization/list", fetch_redirect_response=False)
        self.assertEqual(self.purchase_debt(other), Decimal("13000.00"))
        self.assertEqual(self.purchase_debt(self.purchase), first_debt)

    def test_organization_payment_without_purchase_is_rejected(self):
        payments = core_models.OrganizationPaymentHistory.objects.count()

        response = self.client.post("/payments/organization/create", {"amount": "7000"})

        self.assertIn("To'lov qaysi xarid uchun ekanini tanlang.", shown_text(response))
        self.assertEqual(core_models.OrganizationPaymentHistory.objects.count(), payments)

    def test_purchase_return_reduces_only_its_purchase_debt(self):
        other = self.make_purchase("4", "5000.00", paid_amount="0")
        other_debt = self.purchase_debt(other)
        first_debt = self.purchase_debt(self.purchase)
        item = self.purchase_return.items.get()

        response = self.client.post(f"/document/purchase-return/update/{self.purchase_return.pk}", {
            "reason": "defective",
            "doc_purchase": self.purchase.pk,
            "status": "completed",
            **formset_data([{"id": item.pk, "product": self.product1.pk, "quantity": "2"}], initial=1),
        })

        self.assertEqual(response.status_code, 302)
        self.purchase_return.refresh_from_db()
        self.assertTrue(self.purchase_return.returned)
        self.assertEqual(self.purchase_debt(self.purchase), first_debt - Decimal("14000.00"))
        self.assertEqual(self.purchase_debt(other), other_debt)
        return_row = core_models.OrganizationPaymentHistory.objects.order_by("-id").first()
        self.assertEqual(return_row.source, "return")

    def test_total_organization_debt_is_sum_of_purchases(self):
        self.make_purchase("4", "5000.00", paid_amount="0")
        self.make_purchase("1", "3000.00", paid_amount="3000.00")

        response = self.client.get("/home")

        self.assertEqual(core_models.OrganizationDebt.objects.count(), 3)
        self.assertEqual(response.context["organization_debt"], "70,000.00")


class UniqueProductTests(LogicRulesTestCase):
    def test_duplicate_product_in_order_form_is_rejected_with_message(self):
        orders = doc_models.DocOrder.objects.count()

        response = self.client.post("/document/sales/create", {
            "customer": self.customer.pk,
            "status": "pending",
            "payment_method": "cash",
            "paid_amount": "0",
            **formset_data([
                {"product": self.warehouse1.pk, "quantity": "1"},
                {"product": self.warehouse1.pk, "quantity": "2"},
            ]),
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn("Bu mahsulot shu hujjatda allaqachon tanlangan.", shown_text(response))
        self.assertNotIn("{'product'", messages_of(response))
        self.assertEqual(doc_models.DocOrder.objects.count(), orders)

    def test_duplicate_of_saved_row_in_order_update_is_rejected(self):
        item = self.pending_item

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, [
                {"id": item.pk, "product": self.warehouse1.pk, "quantity": "2"},
                {"product": self.warehouse1.pk, "quantity": "5"},
            ], initial=1))

        self.assertIn("Bu mahsulot shu hujjatda allaqachon tanlangan.", shown_text(response))
        self.assertEqual(self.pending_order.items.count(), 1)

    def test_deleted_row_frees_its_product_in_the_same_post(self):
        item = self.pending_item

        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, [
                {"id": item.pk, "product": self.warehouse1.pk, "quantity": "2", "DELETE": "on"},
                {"product": self.warehouse1.pk, "quantity": "5"},
            ], initial=1))

        self.assertEqual(response.status_code, 302)
        new_item = self.pending_order.items.get()
        self.assertNotEqual(new_item.pk, item.pk)
        self.assertEqual(new_item.quantity, Decimal("5.00"))

    def test_duplicate_product_in_order_return_form_is_rejected_with_message(self):
        returns = doc_models.DocOrderReturn.objects.count()

        response = self.client.post("/document/sales-return/create", {
            "waybill_number": self.completed_order.waybill_number,
            "reason": "Nuqson",
            **formset_data([
                {"product": self.warehouse1.pk, "quantity": "1"},
                {"product": self.warehouse1.pk, "quantity": "1"},
            ]),
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn("Bu mahsulot shu hujjatda allaqachon tanlangan.", shown_text(response))
        self.assertEqual(doc_models.DocOrderReturn.objects.count(), returns)

    def test_duplicate_product_db_constraint(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            doc_models.DocOrderItem.objects.create(
                doc_order=self.pending_order, product=self.warehouse1, quantity=1)

        with self.assertRaises(IntegrityError), transaction.atomic():
            doc_models.DocOrderReturnItem.objects.create(
                return_order=self.order_return, product=self.warehouse1, quantity=1)
