from decimal import Decimal

import unittest

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

import src.core.models as core_models
import src.documents.models as doc_models
from src.mobile_api.debts.models import CustomerDebtPayment, DebtAdjustment


User = get_user_model()


def dec(value) -> Decimal:
    return Decimal(str(value))


@unittest.skipUnless(settings.MOBILE_API_ENABLED, "Mobil API o'chirilgan (MOBILE_API_ENABLED=False)")
class MobileDebtsAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="debt_user", password="pass12345")

        self.category = core_models.ProductCategory.objects.create(name="Cat")
        self.measurement = core_models.ProductMeasurement.objects.create(name="pcs")
        self.product1 = core_models.Product.objects.create(name="P1", category=self.category, measurement=self.measurement)
        self.product2 = core_models.Product.objects.create(name="P2", category=self.category, measurement=self.measurement)
        self.product3 = core_models.Product.objects.create(name="P3", category=self.category, measurement=self.measurement)

        doc_models.Warehouse.objects.create(product=self.product1, quantity=100, sell_price="1.00")
        doc_models.Warehouse.objects.create(product=self.product2, quantity=100, sell_price="1.00")
        doc_models.Warehouse.objects.create(product=self.product3, quantity=100, sell_price="1.00")

        self.customer = core_models.Customer.objects.create(first_name="John", last_name="Debt", phone_number="+998")
        self.customer2 = core_models.Customer.objects.create(first_name="Ali", last_name="Valiyev", phone_number="+999")

        self.login_url = "/api/mobile/auth/login/"
        self.orders_url = "/api/mobile/orders/"
        self.debts_url = "/api/mobile/debts/"

    def _auth(self):
        res = self.client.post(self.login_url, {"username": "debt_user", "password": "pass12345"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")

    def _create_order(self, *, customer, product_id: int, total: str, paid: str = "0.00") -> int:
        """Creates a COMPLETED order: the price comes from the warehouse, debt appears only on completion."""
        doc_models.Warehouse.objects.filter(product_id=product_id).update(sell_price=total)
        res = self.client.post(
            self.orders_url,
            {
                "customer_id": customer.id,
                "items": [{"product_id": product_id, "quantity": "1"}],
                "paid_amount": paid,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        done = self.client.post(
            f"{self.orders_url}change-status/",
            {"order_id": res.data["id"], "status": "completed"},
            format="json",
        )
        self.assertEqual(done.status_code, 200)
        return res.data["id"]

    def test_debt_list_and_detail_match_minimal_contract(self):
        self._auth()
        order1_id = self._create_order(customer=self.customer, product_id=self.product1.id, total="50000.00")
        self._create_order(customer=self.customer, product_id=self.product2.id, total="30000.00")
        self._create_order(customer=self.customer2, product_id=self.product3.id, total="20000.00")

        listing = self.client.get(self.debts_url)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["count"], 2)
        self.assertIsNone(listing.data["next"])
        self.assertIsNone(listing.data["previous"])
        self.assertEqual(dec(listing.data["total_all_debts"]), Decimal("100000.00"))
        self.assertEqual(len(listing.data["results"]), 2)

        row = listing.data["results"][0]
        self.assertIn("customer_id", row)
        self.assertIn("full_name", row)
        self.assertIn("total_debt", row)

        detail = self.client.get(f"{self.debts_url}{self.customer.id}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["customer"]["first_name"], "John")
        self.assertEqual(detail.data["customer"]["last_name"], "Debt")
        self.assertEqual(detail.data["customer"]["phone_number"], "+998")
        self.assertEqual(dec(detail.data["total_debt"]), Decimal("80000.00"))
        self.assertEqual(len(detail.data["orders"]), 2)
        self.assertEqual(detail.data["orders"][0]["order_id"], order1_id)
        self.assertEqual(dec(detail.data["orders"][0]["debt_amount"]), Decimal("50000.00"))
        self.assertEqual(dec(detail.data["orders"][0]["total_amount"]), Decimal("50000.00"))

    def test_payment_fifo_history_and_rollback(self):
        self._auth()
        order1_id = self._create_order(customer=self.customer, product_id=self.product1.id, total="50000.00")
        order2_id = self._create_order(customer=self.customer, product_id=self.product2.id, total="30000.00")

        pay = self.client.post(
            f"{self.debts_url}pay/",
            {"customer_id": self.customer.id, "amount": "60000.00"},
            format="json",
        )
        self.assertEqual(pay.status_code, 201)
        self.assertEqual(pay.data["message"], "ok")
        payment = CustomerDebtPayment.objects.get(customer=self.customer)

        payment_list = self.client.get(f"{self.debts_url}{self.customer.id}/payments/")
        self.assertEqual(payment_list.status_code, 200)
        self.assertEqual(payment_list.data["count"], 1)
        self.assertIsNone(payment_list.data["next"])
        self.assertIsNone(payment_list.data["previous"])
        self.assertEqual(dec(payment_list.data["total_paid"]), Decimal("60000.00"))
        self.assertEqual(len(payment_list.data["results"]), 1)
        self.assertEqual(payment_list.data["results"][0]["created_by"], "debt_user")

        o1 = doc_models.DocOrder.objects.get(pk=order1_id)
        o2 = doc_models.DocOrder.objects.get(pk=order2_id)
        self.assertEqual(dec(o1.debt_amount), Decimal("0.00"))
        self.assertEqual(dec(o2.debt_amount), Decimal("20000.00"))

        debt = core_models.CustomerDebt.objects.get(customer=self.customer)
        self.assertEqual(dec(debt.total_debt), Decimal("20000.00"))

        delete = self.client.delete(f"{self.debts_url}pay/{payment.id}/")
        self.assertEqual(delete.status_code, 204)

        payment_list = self.client.get(f"{self.debts_url}{self.customer.id}/payments/")
        self.assertEqual(payment_list.data["count"], 0)
        self.assertEqual(dec(payment_list.data["total_paid"]), Decimal("0.00"))
        self.assertEqual(payment_list.data["results"], [])

        o1.refresh_from_db()
        o2.refresh_from_db()
        self.assertEqual(dec(o1.debt_amount), Decimal("50000.00"))
        self.assertEqual(dec(o2.debt_amount), Decimal("30000.00"))

        debt.refresh_from_db()
        self.assertEqual(dec(debt.total_debt), Decimal("80000.00"))

    def test_adjustments_have_history_and_do_not_touch_orders(self):
        self._auth()
        order_id = self._create_order(customer=self.customer, product_id=self.product1.id, total="50000.00")

        adj1 = self.client.post(
            f"{self.debts_url}adjust/",
            {"customer_id": self.customer.id, "amount": "30000.00", "comment": "tuzatish"},
            format="json",
        )
        self.assertEqual(adj1.status_code, 201)
        self.assertEqual(adj1.data["message"], "ok")

        debt = core_models.CustomerDebt.objects.get(customer=self.customer)
        self.assertEqual(dec(debt.total_debt), Decimal("30000.00"))

        order = doc_models.DocOrder.objects.get(pk=order_id)
        self.assertEqual(dec(order.debt_amount), Decimal("50000.00"))

        history = self.client.get(f"{self.debts_url}{self.customer.id}/adjustments/")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data["count"], 1)
        self.assertIsNone(history.data["next"])
        self.assertIsNone(history.data["previous"])
        self.assertEqual(len(history.data["results"]), 1)
        self.assertEqual(dec(history.data["results"][0]["amount"]), Decimal("-20000.00"))
        self.assertEqual(history.data["results"][0]["comment"], "tuzatish")
        self.assertEqual(history.data["results"][0]["created_by"], "debt_user")

    def test_validation_and_removed_old_debt_routes(self):
        unauth = self.client.post(
            f"{self.debts_url}pay/",
            {"customer_id": self.customer.id, "amount": "1000.00"},
            format="json",
        )
        self.assertEqual(unauth.status_code, 401)

        self._auth()

        bad_payment = self.client.post(
            f"{self.debts_url}pay/",
            {"customer_id": self.customer.id, "amount": "-1.00"},
            format="json",
        )
        self.assertEqual(bad_payment.status_code, 400)

        bad_adjust = self.client.post(
            f"{self.debts_url}adjust/",
            {"customer_id": self.customer.id, "amount": "0.00", "comment": "x"},
            format="json",
        )
        self.assertEqual(bad_adjust.status_code, 400)

        removed = self.client.get("/api/mobile/money/debt/")
        self.assertEqual(removed.status_code, 404)

    def test_mismatch_is_auto_synced_without_error(self):
        self._auth()
        self._create_order(customer=self.customer, product_id=self.product1.id, total="50000.00")

        core_models.CustomerDebt.objects.filter(customer=self.customer).update(total_debt=Decimal("1.00"))

        with self.assertLogs("src.mobile_api.debts.services", level="INFO") as logs:
            pay = self.client.post(
                f"{self.debts_url}pay/",
                {"customer_id": self.customer.id, "amount": "10000.00"},
                format="json",
            )
        self.assertEqual(pay.status_code, 201)
        self.assertIn("Debt auto-synced for customer", "\n".join(logs.output))

        debt = core_models.CustomerDebt.objects.get(customer=self.customer)
        self.assertEqual(dec(debt.total_debt), Decimal("40000.00"))

        core_models.CustomerDebt.objects.filter(customer=self.customer).update(total_debt=Decimal("2.00"))

        with self.assertLogs("src.mobile_api.debts.services", level="INFO") as logs:
            adjust = self.client.post(
                f"{self.debts_url}adjust/",
                {"customer_id": self.customer.id, "amount": "35000.00", "comment": "fix"},
                format="json",
            )
        self.assertEqual(adjust.status_code, 201)
        self.assertIn("Debt auto-synced for customer", "\n".join(logs.output))

        debt.refresh_from_db()
        self.assertEqual(dec(debt.total_debt), Decimal("35000.00"))

    def test_pending_order_is_not_a_debt(self):
        self._auth()
        doc_models.Warehouse.objects.filter(product_id=self.product1.id).update(sell_price="50000.00")
        res = self.client.post(
            self.orders_url,
            {
                "customer_id": self.customer.id,
                "items": [{"product_id": self.product1.id, "quantity": "1"}],
                "paid_amount": "0.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201)

        listing = self.client.get(self.debts_url)
        self.assertEqual(listing.data["count"], 0)

        detail = self.client.get(f"{self.debts_url}{self.customer.id}/")
        self.assertEqual(dec(detail.data["total_debt"]), Decimal("0.00"))
        self.assertEqual(detail.data["orders"], [])

        pay = self.client.post(
            f"{self.debts_url}pay/",
            {"customer_id": self.customer.id, "amount": "1000.00"},
            format="json",
        )
        self.assertEqual(pay.status_code, 400)
