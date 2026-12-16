from decimal import Decimal

from django.db import transaction
from django.dispatch import receiver
from django.db.models.signals import post_save

import src.documents.models as models


@receiver(post_save, sender=models.ProductResidual)
def write_to_warehouse(sender, instance, created, **kwargs):
    # only a new residual adds stock: re-saving (e.g. in the admin) must not add it again
    if not created:
        return
    with transaction.atomic():
        warehouse_first = (
            models.Warehouse.objects.select_for_update()
            .filter(product=instance.product)
            .first()
        )
        if warehouse_first is not None:
            warehouse_first.quantity = Decimal(warehouse_first.quantity or 0) + Decimal(instance.quantity or 0)
            warehouse_first.save()
        else:
            models.Warehouse.objects.create(product=instance.product, quantity=Decimal(instance.quantity or 0))
