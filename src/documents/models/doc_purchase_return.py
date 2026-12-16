from django.utils.translation import gettext
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
import src.core.models as core_models
from src.documents.models import Warehouse, DocPurchase, DocPurchaseItem


class DocPurchaseReturn(core_models.BaseModel):
    reason = models.CharField(max_length=255, null=True, blank=True,
                              choices=core_models.CONSTANTS.DOC_PURCHASE_RETURN_REASON.CHOICES)
    status = models.CharField(max_length=255, null=True, blank=True,
                              choices=core_models.CONSTANTS.DOC_ORDER_RETURN_STATUS.CHOICES, default="pending")
    total_purchase_sum = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    doc_purchase = models.ForeignKey("DocPurchase", on_delete=models.CASCADE, related_name="doc_return",
                                     null=True, blank=True)
    return_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00, null=True, blank=True)
    returned = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.pk} {self.reason} {self.added_at.strftime('%d.%m.%Y %H:%M')}"

    @property
    def get_reason(self):
        if self.reason == core_models.CONSTANTS.DOC_PURCHASE_RETURN_REASON.defective:
            return gettext("Nuqsonli")

    @property
    def get_status(self):
        if self.status == core_models.CONSTANTS.DOC_ORDER_RETURN_STATUS.pending:
            return gettext("Kutilmoqda")
        elif self.status == core_models.CONSTANTS.DOC_ORDER_RETURN_STATUS.completed:
            return gettext("Qaytarildi")

    def calculate_return_amount(self):
        total_paid = Decimal(self.doc_purchase.paid_amount)
        total_sum = Decimal(self.doc_purchase.total_purchase_sum)
        return_amount = self.total_purchase_sum

        if total_paid < total_sum:
            remaining_balance = total_sum - total_paid
            if self.total_purchase_sum <= remaining_balance:
                return_amount = Decimal('0')
            else:
                return_amount = self.total_purchase_sum - remaining_balance
        else:
            return_amount = self.total_purchase_sum

        self.return_amount = return_amount

    def calculation(self):
        """Must be called inside transaction.atomic: rows are locked with select_for_update()."""
        if self.status == "completed":
            if not self.returned:
                if not self.doc_purchase_id:
                    raise ValidationError(gettext("Qaytarish hujjatiga xarid biriktirilmagan."))
                self.doc_purchase = DocPurchase.objects.select_for_update().get(pk=self.doc_purchase_id)
                if not self.doc_purchase.writen_to_warehouse:
                    raise ValidationError(gettext("Yakunlanmagan xarid bo'yicha qaytarish qilib bo'lmaydi."))

                items = self.items.select_related("product")
                for i in items:
                    returned_product_first = (
                        DocPurchaseItem.objects.select_for_update()
                        .filter(doc_purchase=self.doc_purchase, product_id=i.product_id)
                        .order_by("-id")
                        .first()
                    )
                    if returned_product_first is None:
                        raise ValidationError(f"Qaytarilayotgan mahsulot xaridda topilmadi: {i.product}")
                    if i.quantity > returned_product_first.quantity:
                        raise ValidationError(gettext("Qaytarilgan miqdor sotib olingan miqdordan ko'p bo'lishi mumkin emas."))
                    returned_product_first.quantity -= i.quantity
                    returned_product_first.save()

                    warehouse = (
                        Warehouse.objects.select_for_update()
                        .filter(product_id=i.product_id)
                        .order_by("id")
                        .first()
                    )
                    if warehouse is None:
                        raise ValidationError(f"Mahsulot omborda topilmadi: {i.product}")
                    if Decimal(warehouse.quantity or 0) < Decimal(i.quantity):
                        raise ValidationError(f"Omborda yetarli mahsulot yo'q: {i.product}")
                    warehouse.quantity = Decimal(warehouse.quantity or 0) - Decimal(i.quantity)
                    warehouse.save()

                if self.doc_purchase.remaining_balance <= self.total_purchase_sum:
                    amount = self.doc_purchase.remaining_balance
                else:
                    amount = self.total_purchase_sum

                debt = (
                    core_models.OrganizationDebt.objects.select_for_update()
                    .filter(doc_purchase_id=self.doc_purchase_id)
                    .first()
                )
                if amount > 0:
                    if debt:
                        debt.debt_amount -= amount
                        debt.save()

                        core_models.OrganizationPaymentHistory.objects.create(
                            doc_purchase=self.doc_purchase,
                            amount=amount,
                            payment_type="payment",
                            source=core_models.CONSTANTS.ORGANIZATION_PAYMENT_SOURCE.return_,
                        )

                if self.doc_purchase.total_purchase_sum == self.doc_purchase.paid_amount:
                    self.doc_purchase.paid_amount -= self.total_purchase_sum

                self.doc_purchase.calculate_total()
                self.doc_purchase.save()

                if self.return_amount != 0:
                    self.doc_purchase.paid_amount = self.doc_purchase.total_purchase_sum
                    if debt and debt.debt_amount == 0:
                        debt.receivable_amount = Decimal(debt.receivable_amount or 0) + Decimal(self.return_amount)
                        debt.save()

                self.doc_purchase.save()

            self.returned = True

    class Meta:
        db_table = 'doc_purchase_returns'
        ordering = ["-id"]
        verbose_name = "Document Purchase Return"
        verbose_name_plural = "Document Purchase Returns"


class DocPurchaseReturnItem(core_models.BaseModel):
    doc_purchase_return = models.ForeignKey(DocPurchaseReturn, on_delete=models.CASCADE, null=True, blank=True,
                                            related_name='items')
    product = models.ForeignKey(core_models.Product, on_delete=models.SET_NULL, related_name="purchase_return",
                                null=True, blank=True)
    quantity = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    purchase_price = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    purchase_sum = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)

    def __str__(self):
        return f"{self.pk} {self.product.name} {self.quantity}"

    def save(self, *args, **kwargs):
        self.purchase_sum = Decimal(self.quantity) * Decimal(self.purchase_price)
        super().save(*args, **kwargs)

    class Meta:
        db_table = 'doc_purchase_return_items'
        verbose_name = "Document Purchase Return Item"
        verbose_name_plural = "Document Purchase Return Items"
