from decimal import Decimal

from django.db.models.signals import post_save

import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase, formset_data


class PurchaseCreatedAsCompletedTests(WebFixtureTestCase):
    """A purchase posted as "completed" on the create page: stock must be written, never skipped."""

    def post_completed(self, paid_amount="0"):
        return self.client.post("/document/purchase/create", {
            "supplier": "Darhol kirim",
            "status": "completed",
            "paid_amount": paid_amount,
            **formset_data([
                {"product": self.product1.pk, "quantity": "6", "purchase_price": "7000"},
                {"product": self.product2.pk, "quantity": "2.5", "purchase_price": "4000"},
            ]),
        })

    def test_purchase_cannot_be_created_as_completed(self):
        inserts = []

        def remember_insert(sender, instance, created, **kwargs):
            if created:
                inserts.append((instance.status, instance.writen_to_warehouse))

        post_save.connect(remember_insert, sender=doc_models.DocPurchase)
        try:
            response = self.post_completed()
        finally:
            post_save.disconnect(remember_insert, sender=doc_models.DocPurchase)

        purchase = doc_models.DocPurchase.objects.order_by("-id").first()
        self.assertRedirects(response, f"/document/purchase/update/{purchase.pk}", fetch_redirect_response=False)
        # the row is inserted as pending; "completed" is set only after its lines exist
        self.assertEqual(inserts, [("pending", False)])
        # and the broken state "completed but never written to the warehouse" does not exist
        self.assertEqual(purchase.status, "completed")
        self.assertTrue(purchase.writen_to_warehouse)
        self.assertFalse(doc_models.DocPurchase.objects.filter(status="completed", writen_to_warehouse=False).exists())

    def test_purchase_completed_at_create_writes_stock(self):
        stock1, stock2 = self.stock(self.warehouse1), self.stock(self.warehouse2)

        self.post_completed(paid_amount="30000")

        purchase = doc_models.DocPurchase.objects.order_by("-id").first()
        self.assertEqual(self.stock(self.warehouse1), stock1 + Decimal("6"))
        self.assertEqual(self.stock(self.warehouse2), stock2 + Decimal("2.5"))
        self.assertEqual(
            sorted(doc_models.ProductResidual.objects.filter(party=purchase).values_list("product_id", "quantity")),
            sorted([(self.product1.pk, Decimal("6.00")), (self.product2.pk, Decimal("2.50"))]))
        self.assertEqual(purchase.total_purchase_sum, Decimal("52000.00"))
        # the same money rows as completing through the update page: paid 30 000, debt 22 000
        self.assertEqual(purchase.organization_debt.debt_amount, Decimal("22000.00"))

    def test_completed_purchase_is_written_only_once(self):
        self.post_completed()
        purchase = doc_models.DocPurchase.objects.order_by("-id").first()
        stock = self.stock(self.warehouse1)

        purchase.save()

        self.assertEqual(self.stock(self.warehouse1), stock)
        self.assertEqual(doc_models.ProductResidual.objects.filter(party=purchase).count(), 2)

    def test_overpaid_completed_purchase_writes_nothing(self):
        stock = self.stock(self.warehouse1)
        purchases = doc_models.DocPurchase.objects.count()

        response = self.post_completed(paid_amount="52000.01")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(doc_models.DocPurchase.objects.count(), purchases)
        self.assertEqual(self.stock(self.warehouse1), stock)
