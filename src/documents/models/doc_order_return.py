from django.utils.translation import gettext, gettext_lazy
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models

import src.core.models as core_models
import src.documents.models as document_models


class DocOrderReturn(core_models.BaseModel):
    doc_order = models.ForeignKey("DocOrder", on_delete=models.CASCADE, related_name="return_order", null=True,
                                  blank=True)
    reason = models.CharField(max_length=255, null=True, blank=True)
    status = models.CharField(max_length=255, null=True, blank=True,
                              choices=core_models.CONSTANTS.DOC_ORDER_RETURN_STATUS.CHOICES, default="pending")
    total_sum = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    return_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    returned = models.BooleanField(default=False)
    completed_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Yakunlangan vaqt",
        help_text=gettext_lazy("Qaytarish qachon yakunlangan (mahsulot omborga qaytgan). Kunlik hisobot shu sanaga qaraydi."),
    )

    def __str__(self):
        return f"{self.doc_order} - {self.reason}"

    @property
    def get_status(self):
        if self.status == "pending":
            return gettext("Kutilmoqda")
        else:
            return gettext("Qaytarib olindi")

    def calculate_return_amount(self):
        total_paid = Decimal(self.doc_order.paid_amount)
        total_sum = Decimal(self.doc_order.total_sum)
        return_amount = self.total_sum

        if total_paid < total_sum:
            remaining_balance = total_sum - total_paid
            if self.total_sum <= remaining_balance:
                return_amount = Decimal('0')
            else:
                return_amount = self.total_sum - remaining_balance
        else:
            return_amount = self.total_sum

        self.return_amount = return_amount

    def fix_amounts(self):
        """Must be called inside transaction.atomic: rows are locked with select_for_update()."""
        if self.status == "completed":
            if not self.returned:
                if not self.doc_order_id:
                    raise ValidationError(gettext("Qaytarish hujjatiga buyurtma biriktirilmagan."))
                self.doc_order = document_models.DocOrder.objects.select_for_update().get(pk=self.doc_order_id)
                if not self.doc_order.is_completed:
                    raise ValidationError(gettext("Yakunlanmagan buyurtma bo'yicha qaytarish qilib bo'lmaydi."))

                items = self.items.select_related("product__product")
                for item in items:
                    order_item_first = (
                        document_models.DocOrderItem.objects.select_for_update()
                        .filter(doc_order=self.doc_order, product=item.product)
                        .order_by("id")
                        .first()
                    )
                    if order_item_first is None:
                        error = ValidationError(f"Qaytarilayotgan mahsulot buyurtmada topilmadi: {item.product}")
                        error.warehouse_id = item.product_id
                        raise error
                    if item.quantity > order_item_first.quantity:
                        error = ValidationError(gettext("Qaytarilgan miqdor sotilgan miqdordan ko'p bo'lishi mumkin emas."))
                        error.warehouse_id = item.product_id
                        raise error
                    order_item_first.quantity -= item.quantity
                    order_item_first.save()

                    warehouse = document_models.Warehouse.objects.select_for_update().get(pk=item.product_id)
                    warehouse.quantity = Decimal(warehouse.quantity or 0) + Decimal(item.quantity)
                    warehouse.save()

                if self.doc_order.remaining_balance <= self.total_sum:
                    amount = self.doc_order.remaining_balance
                else:
                    amount = self.total_sum

                if amount > 0:
                    first_debt = (
                        core_models.CustomerDebt.objects.select_for_update()
                        .filter(customer=self.doc_order.customer)
                        .order_by("id")
                        .first()
                    )
                    if first_debt:
                        first_debt.total_debt -= amount
                        first_debt.save()

                        core_models.PaymentHistory.objects.create(
                            doc_order=self.doc_order,
                            customer=self.doc_order.customer,
                            amount=amount,
                            payment_type="payment",
                            source=core_models.CONSTANTS.PAYMENT_SOURCE.return_,
                        )

                if self.doc_order.total_sum == self.doc_order.paid_amount:
                    self.doc_order.paid_amount -= self.total_sum

                self.doc_order.calculate_total_sum()

                if self.return_amount != 0:
                    self.doc_order.paid_amount = self.doc_order.total_sum

                self.doc_order.save()
                self.returned = True

    class Meta:
        db_table = "doc_order_returns"
        ordering = ["-id"]
        verbose_name = "Document Order Return"
        verbose_name_plural = "Document Order Returns"


class DocOrderReturnItem(core_models.BaseModel):
    return_order = models.ForeignKey("DocOrderReturn", on_delete=models.CASCADE,
                                     related_name="items", null=True, blank=True)
    product = models.ForeignKey("Warehouse", on_delete=models.CASCADE,
                                related_name="return_order", null=True, blank=True)
    quantity = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    sold_price = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    sold_price_sum = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)

    def __str__(self):
        return f"{self.return_order} - {self.product} - {self.quantity}"

    def save(self, *args, **kwargs):
        if self.product_id is None:
            raise ValidationError(gettext("Mahsulot tanlanmagan."))
        if self._state.adding or not self.pk:
            product_changed = True
        else:
            old_product_id = (
                DocOrderReturnItem.objects.filter(pk=self.pk).values_list("product_id", flat=True).first()
            )
            product_changed = old_product_id != self.product_id
        if product_changed:
            if self.return_order is None:
                raise ValidationError(gettext("Qaytarish hujjati tanlanmagan."))
            sold_line = (
                document_models.DocOrderItem.objects
                .filter(doc_order_id=self.return_order.doc_order_id, product_id=self.product_id)
                .values_list("sale_price", flat=True)
                .first()
            )
            if sold_line is None:
                raise ValidationError(gettext("Bu mahsulot qaytarilayotgan buyurtmada yo'q."))
            self.sold_price = sold_line
        self.sold_price_sum = self.quantity * self.sold_price
        super().save(*args, **kwargs)

    class Meta:
        db_table = "doc_order_returns_items"
        ordering = ["-id"]
        verbose_name = "Document Order Return Item"
        verbose_name_plural = "Document Order Return Items"
        constraints = [
            models.UniqueConstraint(fields=["return_order", "product"], name="uniq_doc_order_return_item_product"),
        ]
