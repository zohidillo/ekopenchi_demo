from decimal import Decimal

import unittest

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

import src.core.models as core_models
import src.documents.models as doc_models


User = get_user_model()


def dec(value) -> Decimal:
    return Decimal(str(value))


@unittest.skipUnless(settings.MOBILE_API_ENABLED, "Mobil API o'chirilgan (MOBILE_API_ENABLED=False)")
class MobileOrdersAPITests(APITestCase):
    """
    Rules: item prices always come from Warehouse.sell_price, and an order touches
    stock and customer debt only once - when it is completed (DocOrderService.complete_order).
    """

    def setUp(self):
        self.user = User.objects.create_user(username="order_user", password="pass12345")

        self.category = core_models.ProductCategory.objects.create(name="Cat")
        self.measurement = core_models.ProductMeasurement.objects.create(name="pcs")
        self.product1 = core_models.Product.objects.create(name="P1", category=self.category, measurement=self.measurement)
        self.product2 = core_models.Product.objects.create(name="P2", category=self.category, measurement=self.measurement)

        self.warehouse1 = doc_models.Warehouse.objects.create(product=self.product1, quantity=100, sell_price="10000.00")
        self.warehouse2 = doc_models.Warehouse.objects.create(product=self.product2, quantity=100, sell_price="5000.00")

        self.customer = core_models.Customer.objects.create(first_name="John", last_name="Doe", phone_number="+998")

        self.login_url = "/api/mobile/auth/login/"
        self.orders_url = "/api/mobile/orders/"
        self.change_status_url = "/api/mobile/orders/change-status/"

    def _auth(self):
        res = self.client.post(self.login_url, {"username": "order_user", "password": "pass12345"}, format="json")
        self.assertEqual(res.status_code, 200)
        token = res.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def _create(self, items, paid_amount="0.00"):
        res = self.client.post(
            self.orders_url,
            {"customer_id": self.customer.id, "items": items, "paid_amount": paid_amount},
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        return res

    def _complete(self, order_id):
        return self.client.post(self.change_status_url, {"order_id": order_id, "status": "completed"}, format="json")

    def _customer_debt(self):
        return dec(core_models.CustomerDebt.objects.get(customer=self.customer).total_debt)

    def test_create_order_multiple_items_total_and_debt(self):
        self._auth()
        res = self._create(
            [
                {"product_id": self.product1.id, "quantity": "2"},
                {"product_id": self.product2.id, "quantity": "1"},
            ],
            paid_amount="15000.00",
        )

        self.assertEqual(dec(res.data["total_amount"]), Decimal("25000.00"))
        self.assertEqual(dec(res.data["paid_amount"]), Decimal("15000.00"))
        self.assertEqual(dec(res.data["debt_amount"]), Decimal("10000.00"))

        order_id = res.data["id"]
        order = doc_models.DocOrder.objects.get(pk=order_id)
        self.assertEqual(dec(order.total_sum), Decimal("25000.00"))
        self.assertEqual(dec(order.paid_amount), Decimal("15000.00"))
        self.assertEqual(dec(order.debt_amount), Decimal("10000.00"))
        self.assertFalse(order.is_completed)

        items = list(doc_models.DocOrderItem.objects.filter(doc_order=order).order_by("id"))
        self.assertEqual(len(items), 2)
        self.assertEqual(dec(items[0].sale_price), Decimal("10000.00"))
        self.assertEqual(dec(items[0].sale_sum), Decimal("20000.00"))
        self.assertEqual(dec(items[1].sale_price), Decimal("5000.00"))
        self.assertEqual(dec(items[1].sale_sum), Decimal("5000.00"))

        # a pending order is only a draft: no debt and no stock movement yet
        self.assertEqual(self._customer_debt(), Decimal("0.00"))
        self.warehouse1.refresh_from_db()
        self.assertEqual(self.warehouse1.quantity, 100)

    def test_update_order_replaces_items_and_recalculates_debt(self):
        self._auth()
        create = self._create(
            [
                {"product_id": self.product1.id, "quantity": "2"},
                {"product_id": self.product2.id, "quantity": "1"},
            ],
            paid_amount="15000.00",
        )
        order_id = create.data["id"]

        update = self.client.put(
            f"{self.orders_url}{order_id}/",
            {
                "customer_id": self.customer.id,
                "items": [
                    {"product_id": self.product1.id, "quantity": "2"},
                ],
                "paid_amount": "5000.00",
            },
            format="json",
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(dec(update.data["total_amount"]), Decimal("20000.00"))
        self.assertEqual(dec(update.data["debt_amount"]), Decimal("15000.00"))

        order = doc_models.DocOrder.objects.get(pk=order_id)
        self.assertEqual(dec(order.total_sum), Decimal("20000.00"))
        self.assertEqual(dec(order.paid_amount), Decimal("5000.00"))
        self.assertEqual(dec(order.debt_amount), Decimal("15000.00"))

        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.items.first().product.product_id, self.product1.id)

        self.assertEqual(self._customer_debt(), Decimal("0.00"))

    def test_mobile_complete_decreases_stock_and_counts_debt_once(self):
        self._auth()
        create = self._create(
            [
                {"product_id": self.product1.id, "quantity": "2"},
                {"product_id": self.product2.id, "quantity": "1"},
            ],
            paid_amount="15000.00",
        )
        order_id = create.data["id"]

        done = self._complete(order_id)
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.data["status"], "completed")

        order = doc_models.DocOrder.objects.get(pk=order_id)
        self.assertTrue(order.is_completed)
        self.assertEqual(dec(order.debt_amount), Decimal("10000.00"))
        self.assertEqual(self._customer_debt(), Decimal("10000.00"))

        self.warehouse1.refresh_from_db()
        self.warehouse2.refresh_from_db()
        self.assertEqual(self.warehouse1.quantity, 98)
        self.assertEqual(self.warehouse2.quantity, 99)

        history = core_models.PaymentHistory.objects.filter(doc_order=order)
        self.assertEqual(dec(history.get(payment_type="payment").amount), Decimal("15000.00"))
        self.assertEqual(dec(history.get(payment_type="debt").amount), Decimal("10000.00"))

        again = self._complete(order_id)
        self.assertEqual(again.status_code, 400)
        self.assertEqual(self._customer_debt(), Decimal("10000.00"))
        self.warehouse1.refresh_from_db()
        self.assertEqual(self.warehouse1.quantity, 98)

    def test_mobile_complete_with_insufficient_stock_returns_400_and_changes_nothing(self):
        self._auth()
        create = self._create([{"product_id": self.product1.id, "quantity": "5"}])
        order_id = create.data["id"]
        doc_models.Warehouse.objects.filter(pk=self.warehouse1.pk).update(quantity=3)

        done = self._complete(order_id)

        self.assertEqual(done.status_code, 400)
        self.assertIn("detail", done.data)
        order = doc_models.DocOrder.objects.get(pk=order_id)
        self.assertEqual(order.status, "pending")
        self.assertFalse(order.is_completed)
        self.assertEqual(self._customer_debt(), Decimal("0.00"))
        self.warehouse1.refresh_from_db()
        self.assertEqual(self.warehouse1.quantity, 3)

    def test_completed_order_cannot_be_updated(self):
        self._auth()
        order_id = self._create([{"product_id": self.product1.id, "quantity": "1"}]).data["id"]
        self.assertEqual(self._complete(order_id).status_code, 200)

        update = self.client.put(
            f"{self.orders_url}{order_id}/",
            {
                "customer_id": self.customer.id,
                "items": [{"product_id": self.product1.id, "quantity": "50"}],
                "paid_amount": "0.00",
            },
            format="json",
        )

        self.assertEqual(update.status_code, 400)
        self.assertEqual(self._customer_debt(), Decimal("10000.00"))

    def test_delete_pending_order_does_not_touch_customer_debt(self):
        self._auth()
        order_id = self._create([{"product_id": self.product1.id, "quantity": "1"}]).data["id"]
        self.assertEqual(self._customer_debt(), Decimal("0.00"))

        delete = self.client.delete(f"{self.orders_url}{order_id}/")
        self.assertEqual(delete.status_code, 204)
        self.assertFalse(doc_models.DocOrder.objects.filter(pk=order_id).exists())

        self.assertEqual(self._customer_debt(), Decimal("0.00"))

    def test_delete_completed_order_is_rejected(self):
        self._auth()
        order_id = self._create([{"product_id": self.product1.id, "quantity": "1"}]).data["id"]
        self.assertEqual(self._complete(order_id).status_code, 200)

        delete = self.client.delete(f"{self.orders_url}{order_id}/")

        self.assertEqual(delete.status_code, 400)
        self.assertTrue(doc_models.DocOrder.objects.filter(pk=order_id).exists())
        self.assertEqual(self._customer_debt(), Decimal("10000.00"))
        self.warehouse1.refresh_from_db()
        self.assertEqual(self.warehouse1.quantity, 99)

    def test_create_order_requires_auth(self):
        res = self.client.post(
            self.orders_url,
            {
                "customer_id": self.customer.id,
                "items": [{"product_id": self.product1.id, "quantity": "1"}],
                "paid_amount": "0.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 401)

    def test_change_status_requires_auth(self):
        res = self.client.post(self.change_status_url, {"order_id": 1, "status": "completed"}, format="json")
        self.assertEqual(res.status_code, 401)

    def test_create_order_invalid_input_returns_400(self):
        self._auth()
        res = self.client.post(
            self.orders_url,
            {
                "customer_id": self.customer.id,
                "items": [],
                "paid_amount": "0.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)
