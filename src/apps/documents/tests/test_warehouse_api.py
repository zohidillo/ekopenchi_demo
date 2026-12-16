from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

import src.core.models as core_models
import src.documents.models as document_models


class WarehouseAPITestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user(username="owner", password="pass12345")
        cls.other = User.objects.create_user(username="other", password="pass12345")

        cls.cat1 = core_models.ProductCategory.objects.create(name="Cat 1", created_by=cls.owner, modified_by=cls.owner)
        cls.cat2 = core_models.ProductCategory.objects.create(name="Cat 2", created_by=cls.owner, modified_by=cls.owner)
        cls.measurement = core_models.ProductMeasurement.objects.create(
            name="pcs", created_by=cls.owner, modified_by=cls.owner
        )

        cls.p1 = core_models.Product.objects.create(
            name="Product 1",
            category=cls.cat1,
            measurement=cls.measurement,
            created_by=cls.owner,
            modified_by=cls.owner,
        )
        cls.p2 = core_models.Product.objects.create(
            name="Product 2",
            category=cls.cat2,
            measurement=cls.measurement,
            created_by=cls.owner,
            modified_by=cls.owner,
        )

        cls.w1 = document_models.Warehouse.objects.create(
            product=cls.p1,
            quantity=10,
            sell_price=Decimal("120000.00"),
            created_by=cls.owner,
            modified_by=cls.owner,
        )
        cls.w2 = document_models.Warehouse.objects.create(
            product=cls.p2,
            quantity=5,
            sell_price=Decimal("50000.00"),
            created_by=cls.owner,
            modified_by=cls.owner,
        )

    def test_list_works(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.get("/api/warehouse/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 2)
        self.assertEqual(len(res.data["results"]), 2)
        first = res.data["results"][0]
        self.assertIn("id", first)
        self.assertIn("product", first)
        self.assertIn("category", first)
        self.assertIn("quantity", first)
        self.assertIn("sell_price", first)
        self.assertIn("total_sell_price", first)

    def test_category_filter_works(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.get(f"/api/warehouse/?category={self.cat1.id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data["results"]), 1)
        self.assertEqual(res.data["results"][0]["id"], self.w1.id)
        self.assertEqual(res.data["results"][0]["product"]["name"], "Product 1")
        self.assertEqual(res.data["results"][0]["category"]["name"], "Cat 1")

    def test_price_update_works(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.patch(f"/api/warehouse/{self.w1.id}/price/", {"sell_price": 130000}, format="json")
        self.assertEqual(res.status_code, 200)
        self.w1.refresh_from_db()
        self.assertEqual(self.w1.sell_price, Decimal("130000.00"))

    def test_non_owner_update_denied(self):
        self.client.force_authenticate(user=self.other)
        res = self.client.patch(f"/api/warehouse/{self.w1.id}/price/", {"sell_price": 140000}, format="json")
        self.assertEqual(res.status_code, 403)

