from django.core.management.base import BaseCommand

import src.core.models as core_models
import src.documents.models as models


class Command(BaseCommand):

    def handle(self, *args, **options):
        products = core_models.Product.objects.all()

        doc_purchase = models.DocPurchase.objects.create(supplier="Auto Sale")

        for i in products:
            models.DocPurchaseItem.objects.create(
                doc_purchase=doc_purchase,
                product=i,
                quantity=2,
                purchase_price=10
            )

        doc_purchase.paid_amount = 0
        doc_purchase.status = core_models.CONSTANTS.DOC_PURCHASE_STATUS.completed
        doc_purchase.save()
