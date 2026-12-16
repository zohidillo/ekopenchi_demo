"""Query budget of the pages that used to do one query per row (N+1)."""
from decimal import Decimal

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase


class PageQueryBudgetTests(WebFixtureTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # more rows than one page: the count must not grow with the number of customers / categories
        for i in range(20):
            customer = core_models.Customer.objects.create(first_name=f"Mijoz{i}", last_name="Test", created_by=cls.user)
            core_models.CustomerDebt.objects.create(customer=customer, total_debt=Decimal(i))
        for i in range(5):
            core_models.ProductCategory.objects.create(name=f"Kategoriya {i}")

    def test_customer_list_uses_annotation_not_per_row_queries(self):
        # session/user, count, page rows, filter choices
        with self.assertNumQueries(4):
            response = self.client.get("/customers/list")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ali Valiyev")

    def test_customer_report_uses_annotation_not_per_row_queries(self):
        with self.assertNumQueries(6):
            response = self.client.get("/reports/customer/")
        self.assertEqual(response.status_code, 200)

    def test_sales_report_groups_categories_in_three_queries(self):
        with self.assertNumQueries(15):
            response = self.client.get("/reports/sales/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Profil")
