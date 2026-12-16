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
class MobilePaginationAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="pager", password="pass12345")
        self.login_url = "/api/mobile/auth/login/"
        self.products_url = "/api/mobile/product/"
        self.customers_url = "/api/mobile/money/customers/"
        self.orders_url = "/api/mobile/orders/"
        self.debts_url = "/api/mobile/debts/"

        self.category = core_models.ProductCategory.objects.create(name="Cat")
        self.measurement = core_models.ProductMeasurement.objects.create(name="pcs")

    def _auth(self):
        res = self.client.post(self.login_url, {"username": "pager", "password": "pass12345"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")

    def _create_product(self, index: int):
        product = core_models.Product.objects.create(
            name=f"Product {index}",
            category=self.category,
            measurement=self.measurement,
        )
        doc_models.Warehouse.objects.create(product=product, quantity=200, sell_price="1000.00")
        return product

    def _create_order(self, *, customer, product, price: str = "1000.00"):
        res = self.client.post(
            self.orders_url,
            {
                "customer_id": customer.id,
                "items": [{"product_id": product.id, "quantity": "1", "price": price}],
                "paid_amount": "0.00",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        return res

    def test_mobile_lists_paginate_at_15(self):
        self._auth()

        customers = [
            core_models.Customer.objects.create(
                first_name=f"Name {index}",
                last_name="Customer",
                phone_number=f"+99890{index:02d}",
            )
            for index in range(16)
        ]
        products = [self._create_product(index) for index in range(16)]

        for customer in customers:
            self._create_order(customer=customer, product=products[0])

        customers_page1 = self.client.get(self.customers_url)
        self.assertEqual(customers_page1.status_code, 200)
        self.assertEqual(customers_page1.data["count"], 16)
        self.assertIsNotNone(customers_page1.data["next"])
        self.assertIsNone(customers_page1.data["previous"])
        self.assertEqual(len(customers_page1.data["results"]), 15)

        customers_page2 = self.client.get(f"{self.customers_url}?page=2")
        self.assertEqual(customers_page2.status_code, 200)
        self.assertEqual(customers_page2.data["count"], 16)
        self.assertIsNone(customers_page2.data["next"])
        self.assertIsNotNone(customers_page2.data["previous"])
        self.assertEqual(len(customers_page2.data["results"]), 1)

        products_page1 = self.client.get(self.products_url)
        self.assertEqual(products_page1.status_code, 200)
        self.assertEqual(products_page1.data["count"], 16)
        self.assertIsNotNone(products_page1.data["next"])
        self.assertEqual(len(products_page1.data["results"]), 15)

        products_page2 = self.client.get(f"{self.products_url}?page=2")
        self.assertEqual(products_page2.status_code, 200)
        self.assertEqual(len(products_page2.data["results"]), 1)

        orders_page1 = self.client.get(self.orders_url)
        self.assertEqual(orders_page1.status_code, 200)
        self.assertEqual(orders_page1.data["count"], 16)
        self.assertIsNotNone(orders_page1.data["next"])
        self.assertEqual(len(orders_page1.data["results"]), 15)

        orders_page2 = self.client.get(f"{self.orders_url}?page=2")
        self.assertEqual(orders_page2.status_code, 200)
        self.assertEqual(len(orders_page2.data["results"]), 1)

        debts_page1 = self.client.get(self.debts_url)
        self.assertEqual(debts_page1.status_code, 200)
        self.assertEqual(debts_page1.data["count"], 16)
        self.assertIsNotNone(debts_page1.data["next"])
        self.assertEqual(len(debts_page1.data["results"]), 15)
        self.assertEqual(dec(debts_page1.data["total_all_debts"]), Decimal("16000.00"))

        debts_page2 = self.client.get(f"{self.debts_url}?page=2")
        self.assertEqual(debts_page2.status_code, 200)
        self.assertEqual(len(debts_page2.data["results"]), 1)

    def test_debt_histories_paginate_at_15(self):
        self._auth()

        product = self._create_product(1)
        customer = core_models.Customer.objects.create(first_name="Pager", last_name="History", phone_number="+998")

        self._create_order(customer=customer, product=product, price="160000.00")

        for _ in range(16):
            res = self.client.post(
                f"{self.debts_url}pay/",
                {"customer_id": customer.id, "amount": "10000.00"},
                format="json",
            )
            self.assertEqual(res.status_code, 201)

        payments_page1 = self.client.get(f"{self.debts_url}{customer.id}/payments/")
        self.assertEqual(payments_page1.status_code, 200)
        self.assertEqual(payments_page1.data["count"], 16)
        self.assertIsNotNone(payments_page1.data["next"])
        self.assertEqual(len(payments_page1.data["results"]), 15)

        payments_page2 = self.client.get(f"{self.debts_url}{customer.id}/payments/?page=2")
        self.assertEqual(payments_page2.status_code, 200)
        self.assertEqual(len(payments_page2.data["results"]), 1)

        for _ in range(16):
            res = self.client.post(
                f"{self.debts_url}adjust/",
                {"customer_id": customer.id, "amount": "1000.00", "comment": "adjust"},
                format="json",
            )
            self.assertEqual(res.status_code, 201)

        adjustments_page1 = self.client.get(f"{self.debts_url}{customer.id}/adjustments/")
        self.assertEqual(adjustments_page1.status_code, 200)
        self.assertEqual(adjustments_page1.data["count"], 16)
        self.assertIsNotNone(adjustments_page1.data["next"])
        self.assertEqual(len(adjustments_page1.data["results"]), 15)

        adjustments_page2 = self.client.get(f"{self.debts_url}{customer.id}/adjustments/?page=2")
        self.assertEqual(adjustments_page2.status_code, 200)
        self.assertEqual(len(adjustments_page2.data["results"]), 1)
