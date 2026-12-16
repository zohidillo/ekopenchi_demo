import os
from decimal import Decimal

from django.conf import settings
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase, formset_data, shown_text
from src.services.doc_order_service import DocOrderService


def messages_of(response):
    return " | ".join(str(message) for message in get_messages(response.wsgi_request))


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"))


class RemainingBugsTestCase(WebFixtureTestCase):
    def pay(self, **data):
        return self.client.post("/payments/customer/create", {"customer": self.customer.pk, **data})

    def manual_rows(self, order=None):
        rows = core_models.PaymentHistory.objects.filter(source="manual").exclude(pk=self.customer_payment.pk)
        if order is not None:
            rows = rows.filter(doc_order=order)
        return rows

    def order_post_data(self, order, rows, initial, status="pending", paid_amount="0"):
        return {
            "customer": order.customer_id,
            "status": status,
            "payment_method": "cash",
            "paid_amount": paid_amount,
            **formset_data(rows, initial=initial),
        }

    def make_purchase(self, quantity, price, paid_amount="0", status="completed"):
        purchase = doc_models.DocPurchase.objects.create(supplier="Zavod 2", created_by=self.user)
        doc_models.DocPurchaseItem.objects.create(
            doc_purchase=purchase, product=self.product1, quantity=Decimal(quantity), purchase_price=Decimal(price))
        purchase.paid_amount = Decimal(paid_amount)
        purchase.status = status
        purchase.save()
        purchase.refresh_from_db()
        return purchase

    def complete_purchase_return(self, purchase, quantity):
        purchase_return = doc_models.DocPurchaseReturn.objects.create(
            doc_purchase=purchase, reason="defective", created_by=self.user)
        item = doc_models.DocPurchaseReturnItem.objects.create(
            doc_purchase_return=purchase_return, product=self.product1, quantity=quantity,
            purchase_price=Decimal("7000.00"))
        response = self.client.post(f"/document/purchase-return/update/{purchase_return.pk}", {
            "reason": "defective",
            "doc_purchase": purchase.pk,
            "status": "completed",
            **formset_data([{"id": item.pk, "product": self.product1.pk, "quantity": str(quantity)}], initial=1),
        })
        self.assertEqual(response.status_code, 302, messages_of(response))
        purchase_return.refresh_from_db()
        self.assertTrue(purchase_return.returned)
        return purchase_return

    # ---- BUG-1 / BUG-3: customer payment validation -------------------------------------------------

    def test_payment_against_pending_order_is_rejected(self):
        debt = self.customer_debt()

        response = self.pay(doc_order=self.pending_order.pk, amount="300")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Yakunlanmagan buyurtmaga to'lov qabul qilinmaydi", shown_text(response))
        self.pending_order.refresh_from_db()
        self.assertEqual(self.pending_order.paid_amount, Decimal("0.00"))
        self.assertEqual(self.customer_debt(), debt)
        self.assertFalse(self.manual_rows(self.pending_order).exists())

    def test_payment_against_other_customers_order_is_rejected(self):
        other = core_models.Customer.objects.create(first_name="Boshqa", last_name="Mijoz", created_by=self.user)
        other_order = self.make_order(quantity=1, customer=other)
        self.complete(other_order)
        debt = self.customer_debt()

        response = self.pay(doc_order=other_order.pk, amount="100")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Bu buyurtma tanlangan haridorga tegishli emas.", shown_text(response))
        other_order.refresh_from_db()
        self.assertEqual(other_order.paid_amount, Decimal("0.00"))
        self.assertEqual(self.customer_debt(), debt)
        self.assertEqual(self.customer_debt(other), Decimal("10000.00"))
        self.assertFalse(self.manual_rows(other_order).exists())

    def test_payment_without_order_and_without_old_debt_is_rejected(self):
        debt = self.customer_debt()

        response = self.pay(amount="100")

        self.assertEqual(response.status_code, 200)
        self.assertIn("To'lov qaysi buyurtma uchun ekanini tanlang yoki \"Eski qarz\"ni belgilang.",
                      shown_text(response))
        self.assertEqual(self.customer_debt(), debt)
        self.assertFalse(self.manual_rows().exists())

    def test_payment_with_both_order_and_old_debt_is_rejected(self):
        debt = self.customer_debt()

        response = self.pay(doc_order=self.completed_order.pk, amount="100", old_debt="on")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Bir to'lovda ham buyurtma, ham eski qarz tanlab bo'lmaydi.", shown_text(response))
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.paid_amount, Decimal("10000.00"))
        self.assertEqual(self.customer_debt(), debt)
        self.assertFalse(self.manual_rows().exists())

    def test_payment_amount_zero_or_negative_is_rejected(self):
        debt = self.customer_debt()
        for amount in ("0", "-5", ""):
            with self.subTest(amount=amount):
                response = self.pay(doc_order=self.completed_order.pk, amount=amount)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Summa 0 dan katta bo'lishi kerak.", shown_text(response))
        self.assertEqual(self.customer_debt(), debt)
        self.assertFalse(self.manual_rows().exists())

    def test_payment_above_remaining_order_debt_is_rejected(self):
        debt = self.customer_debt()
        # completed_order: 30 000 total, 10 000 paid -> 20 000 remaining

        response = self.pay(doc_order=self.completed_order.pk, amount="20000.01")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Summa qoldiq qarzdan (20000.00) oshmasligi kerak.", shown_text(response))
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.paid_amount, Decimal("10000.00"))
        self.assertEqual(self.customer_debt(), debt)
        self.assertFalse(self.manual_rows().exists())

        # old debt above the customer's total debt is refused the same way
        response = self.pay(amount="20000.01", old_debt="on")
        self.assertIn("Summa qoldiq qarzdan (20000.00) oshmasligi kerak.", shown_text(response))
        self.assertEqual(self.customer_debt(), debt)

        # exactly the remaining debt is accepted
        response = self.pay(doc_order=self.completed_order.pk, amount="20000")
        self.assertRedirects(response, "/payments/customer/list", fetch_redirect_response=False)
        self.assertEqual(self.customer_debt(), Decimal("0.00"))

    def test_payment_edit_limit_counts_old_amount(self):
        self.pay(doc_order=self.completed_order.pk, amount="5000")
        payment = self.manual_rows(self.completed_order).get()
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.paid_amount, Decimal("15000.00"))
        url = f"/payments/customer/update/{payment.pk}"

        # remaining 15 000 + the row's own 5 000 = 20 000 is still allowed
        response = self.client.post(url, {"amount": "20000"})
        self.assertRedirects(response, "/payments/customer/list", fetch_redirect_response=False)
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("20000.00"))
        self.completed_order.refresh_from_db()
        self.assertEqual(self.completed_order.paid_amount, Decimal("30000.00"))
        self.assertEqual(self.customer_debt(), Decimal("0.00"))

        # one tiyin more than the order is refused; nothing changes
        response = self.client.post(url, {"amount": "20000.01"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Summa qoldiq qarzdan (20000.00) oshmasligi kerak.", shown_text(response))
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("20000.00"))
        self.assertEqual(self.customer_debt(), Decimal("0.00"))

    def test_payment_on_completed_order_reduces_debt_once(self):
        debt_before = self.customer_debt()
        order = self.make_order(quantity=50)  # 50 x 10 000 = 500 000
        self.assertEqual(order.total_sum, Decimal("500000.00"))

        rejected = self.pay(doc_order=order.pk, amount="300")
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(self.customer_debt(), debt_before)

        self.complete(order)
        self.assertEqual(self.customer_debt(), debt_before + Decimal("500000.00"))

        response = self.pay(doc_order=order.pk, amount="300")

        self.assertRedirects(response, "/payments/customer/list", fetch_redirect_response=False)
        order.refresh_from_db()
        self.assertEqual(order.paid_amount, Decimal("300.00"))
        self.assertEqual(self.customer_debt(), debt_before + Decimal("499700.00"))
        rows = core_models.PaymentHistory.objects.filter(doc_order=order)
        self.assertEqual(rows.filter(amount=Decimal("300.00")).count(), 1)
        self.assertEqual(rows.filter(source="manual").count(), 1)
        self.assertEqual(rows.filter(source="sale", payment_type="debt").get().amount, Decimal("500000.00"))

    def test_sales_list_api_for_payment_returns_only_completed_orders(self):
        response = self.client.get(f"/api/sales/list/?customer={self.customer.pk}")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual([row["id"] for row in data], [self.completed_order.pk])
        self.assertEqual(money(data[0]["remaining_balances"]), Decimal("20000.00"))
        self.assertNotIn(self.pending_order.pk, [row["id"] for row in data])

    # ---- BUG-2 / BUG-8: returns ---------------------------------------------------------------------

    def sell_out_product(self):
        product = core_models.Product.objects.create(
            name="Oxirgi", category=self.category, measurement=self.measurement)
        warehouse = doc_models.Warehouse.objects.create(product=product, quantity=1, sell_price=Decimal("8000.00"))
        order = self.make_order(quantity=1, warehouse=warehouse)
        self.complete(order)
        self.assertEqual(self.stock(warehouse), Decimal("0.00"))
        return warehouse, order

    def test_sold_out_product_is_listed_for_return_by_waybill(self):
        warehouse, order = self.sell_out_product()

        response = self.client.get(
            f"/api/products/warehouse/list/?waybill={order.waybill_number}&category={self.category.pk}")

        self.assertEqual(response.status_code, 200)
        rows = {row["id"]: row for row in response.json()}
        self.assertIn(warehouse.pk, rows)
        self.assertEqual(money(rows[warehouse.pk]["order_item_quantity"]), Decimal("1.00"))
        self.assertEqual(money(rows[warehouse.pk]["order_item_price"]), Decimal("8000.00"))
        self.assertEqual(money(rows[warehouse.pk]["quantity"]), Decimal("0.00"))
        # only the products of that order are listed
        self.assertEqual(set(rows), {warehouse.pk})

    def test_order_form_product_list_still_hides_sold_out_products(self):
        warehouse, _ = self.sell_out_product()

        response = self.client.get(f"/api/products/warehouse/list/?category={self.category.pk}")

        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.json()]
        self.assertNotIn(warehouse.pk, ids)
        self.assertIn(self.warehouse1.pk, ids)
        self.assertIn(self.warehouse2.pk, ids)

    def test_return_product_list_contains_sold_price(self):
        # completed_order sold warehouse1 at 10 000; the price rises afterwards
        doc_models.Warehouse.objects.filter(pk=self.warehouse1.pk).update(sell_price=Decimal("12345.00"))

        response = self.client.get(f"/api/products/warehouse/list/?waybill={self.completed_order.waybill_number}")

        rows = {row["id"]: row for row in response.json()}
        self.assertEqual(set(rows), {self.warehouse1.pk})
        self.assertEqual(money(rows[self.warehouse1.pk]["order_item_price"]), Decimal("10000.00"))
        self.assertEqual(money(rows[self.warehouse1.pk]["sell_price"]), Decimal("12345.00"))
        self.assertEqual(money(rows[self.warehouse1.pk]["order_item_quantity"]), Decimal("3.00"))

    def test_unknown_waybill_returns_empty_list(self):
        response = self.client.get("/api/products/warehouse/list/?waybill=YX-9999")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    # ---- BUG-4: warehouse signal --------------------------------------------------------------------

    def test_product_residual_resave_does_not_add_stock(self):
        residual = doc_models.ProductResidual.objects.filter(product=self.product1).order_by("-id").first()
        self.assertEqual(residual.quantity, Decimal("10.00"))
        stock = self.stock(self.warehouse1)

        residual.save()
        residual.quantity = Decimal("999.00")
        residual.save()

        self.assertEqual(self.stock(self.warehouse1), stock)
        # the admin change page is read-only: saving it is refused
        url = f"/admin/documents/productresidual/{residual.pk}/change/"
        response = self.client.post(url, {
            "product": self.product1.pk, "party": self.purchase.pk, "quantity": "999", "_save": "Save"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertEqual(doc_models.ProductResidual.objects.get(pk=residual.pk).quantity, Decimal("999.00"))

    # ---- BUG-5 / BUG-6: purchase return receivable, overpayment -------------------------------------

    def test_second_money_back_purchase_return_adds_to_receivable(self):
        purchase = self.make_purchase(10, "7000", paid_amount="70000")  # fully paid
        debt = core_models.OrganizationDebt.objects.get(doc_purchase=purchase)
        self.assertEqual(debt.debt_amount, Decimal("0.00"))

        first = self.complete_purchase_return(purchase, 1)
        self.assertEqual(first.return_amount, Decimal("7000.00"))
        debt.refresh_from_db()
        self.assertEqual(debt.receivable_amount, Decimal("7000.00"))

        second = self.complete_purchase_return(purchase, 1)
        self.assertEqual(second.return_amount, Decimal("7000.00"))
        debt.refresh_from_db()
        self.assertEqual(debt.receivable_amount, Decimal("14000.00"))

    def test_order_overpayment_is_rejected(self):
        orders = doc_models.DocOrder.objects.count()
        stock = self.stock(self.warehouse1)

        response = self.client.post("/document/sales/create", {
            "customer": self.customer.pk,
            "status": "completed",
            "payment_method": "cash",
            "paid_amount": "999999",
            **formset_data([{"product": self.warehouse1.pk, "quantity": "1"}]),
        })

        # BUG-C: the create page is shown again with the error under the paid amount
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["doc_order_form"].errors["paid_amount"],
                         ["To'langan summa buyurtma summasidan oshmasligi kerak."])
        self.assertIn("To'langan summa buyurtma summasidan oshmasligi kerak.", messages_of(response))
        self.assertEqual(doc_models.DocOrder.objects.count(), orders)
        self.assertEqual(self.stock(self.warehouse1), stock)

        # the same rule on the update form of a pending order (20 000 total)
        rows = [{"id": self.pending_item.pk, "product": self.warehouse1.pk, "quantity": "2"}]
        response = self.client.post(
            f"/document/sales/update/{self.pending_order.pk}",
            self.order_post_data(self.pending_order, rows, initial=1, status="completed", paid_amount="20000.01"))

        self.assertIn("To'langan summa buyurtma summasidan oshmasligi kerak.", messages_of(response))
        self.pending_order.refresh_from_db()
        self.assertFalse(self.pending_order.is_completed)
        self.assertEqual(self.pending_order.paid_amount, Decimal("0.00"))
        self.assertEqual(self.stock(self.warehouse1), stock)

    def test_purchase_overpayment_is_rejected(self):
        purchases = doc_models.DocPurchase.objects.count()
        stock = self.stock(self.warehouse1)

        response = self.client.post("/document/purchase/create", {
            "supplier": "Zavod 2",
            "paid_amount": "28001",
            "status": "pending",
            **formset_data([{"product": self.product1.pk, "quantity": "4", "purchase_price": "7000"}]),
        })

        # BUG-C: the create page is shown again with the error under the paid amount
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["doc_purchase_form"].errors["paid_amount"],
                         ["To'langan summa xarid summasidan oshmasligi kerak."])
        self.assertIn("To'langan summa xarid summasidan oshmasligi kerak.", messages_of(response))
        self.assertEqual(doc_models.DocPurchase.objects.count(), purchases)

        purchase = self.make_purchase(4, "7000", status="pending")
        item = purchase.items.get()
        response = self.client.post(f"/document/purchase/update/{purchase.pk}", {
            "supplier": "Zavod 2",
            "paid_amount": "28000.01",
            "status": "completed",
            **formset_data([{"id": item.pk, "product": self.product1.pk, "quantity": "4", "purchase_price": "7000"}],
                           initial=1),
        })

        self.assertIn("To'langan summa xarid summasidan oshmasligi kerak.", messages_of(response))
        purchase.refresh_from_db()
        self.assertFalse(purchase.writen_to_warehouse)
        self.assertEqual(purchase.paid_amount, Decimal("0.00"))
        self.assertEqual(self.stock(self.warehouse1), stock)

    def test_complete_order_rejects_overpayment(self):
        order = self.make_order(quantity=1, paid_amount=Decimal("10000.01"))
        stock = self.stock(self.warehouse1)
        debt = self.customer_debt()
        order.status = "completed"
        order.save()

        with self.assertRaises(ValidationError):
            DocOrderService.complete_order(order)

        order.refresh_from_db()
        self.assertFalse(order.is_completed)
        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertEqual(self.customer_debt(), debt)
        self.assertFalse(core_models.PaymentHistory.objects.filter(doc_order=order).exists())

    # ---- BUG-7: admin delete ------------------------------------------------------------------------

    def test_admin_cannot_delete_completed_order(self):
        url = f"/admin/documents/docorder/{self.completed_order.pk}/delete/"

        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.client.post("/admin/documents/docorder/", {
            "action": "delete_selected", "_selected_action": [self.completed_order.pk], "post": "yes"})
        self.assertTrue(doc_models.DocOrder.objects.filter(pk=self.completed_order.pk).exists())

        for url in (
            f"/admin/documents/docpurchase/{self.purchase.pk}/delete/",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(doc_models.DocPurchase.objects.filter(pk=self.purchase.pk).exists())

    def test_admin_can_delete_pending_order(self):
        response = self.client.post(f"/admin/documents/docorder/{self.pending_order.pk}/delete/", {"post": "yes"})

        self.assertEqual(response.status_code, 302)
        self.assertFalse(doc_models.DocOrder.objects.filter(pk=self.pending_order.pk).exists())

    # ---- BUG-9 / BUG-10: host and media -----------------------------------------------------------

    def test_no_hardcoded_host_in_templates(self):
        hits = []
        for folder in ("templates", "static"):
            for root, _, files in os.walk(os.path.join(settings.BASE_DIR, folder)):
                for name in files:
                    path = os.path.join(root, name)
                    try:
                        with open(path, encoding="utf-8", errors="ignore") as handle:
                            text = handle.read()
                    except OSError:
                        continue
                    if "127.0.0.1:8088" in text or "localhost:8088" in text:
                        hits.append(os.path.relpath(path, settings.BASE_DIR))
        self.assertEqual(hits, [])

    def test_media_requires_login(self):
        folder = os.path.join(settings.MEDIA_ROOT, "docs")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "_login_check.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("waybill")
        try:
            self.assertEqual(self.client.get("/media/docs/_login_check.txt").status_code, 200)

            self.client.logout()
            response = self.client.get("/media/docs/_login_check.txt")
            self.assertEqual(response.status_code, 302)
            self.assertIn("next=/media/docs/_login_check.txt", response.headers["Location"])
        finally:
            os.remove(path)
