from django.utils.translation import gettext, gettext_lazy
from django.core.exceptions import ValidationError
from django.db import models
import src.core.models as core_models

from decimal import Decimal
from django.utils import timezone


class DocOrder(core_models.BaseModel):
    customer = models.ForeignKey(core_models.Customer, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='doc_orders')
    status = models.CharField(max_length=100, choices=core_models.CONSTANTS.DOC_ORDER_STATUS.CHOICES,
                              default="pending", null=True, blank=True)
    payment_method = models.CharField(max_length=100, choices=core_models.CONSTANTS.DOC_ORDER_PAYMENT_METHOD.CHOICES,
                                      null=True, blank=True)
    payment_status = models.CharField(max_length=100, choices=core_models.CONSTANTS.DOC_ORDER_PAYMENT_STATUS.CHOICES,
                                      null=True, blank=True)
    paid_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00, null=True, blank=True)
    total_sum = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    debt_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    due_date = models.DateField(null=True, blank=True)
    waybill_path = models.CharField(max_length=500, null=True, blank=True)
    waybill_number = models.CharField(max_length=500, null=True, blank=True)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Yakunlangan vaqt",
        help_text=gettext_lazy("Sotuv qachon yakunlangan (ombordan chiqarilgan). Kunlik hisobot va bosh sahifa shu sanaga qaraydi."),
    )

    def __str__(self):
        return f"{self.waybill_number} {self.customer.get_full_name if self.customer else None} {self.added_at.strftime('%d.%m.%Y %H:%M')}"

    @property
    def remaining_balance(self):
        return Decimal(self.total_sum) - Decimal(self.paid_amount or 0)

    @property
    def get_status(self):
        if self.status == "pending":
            return gettext("Kutilmoqda")
        else:
            return gettext("Sotilgan")

    @property
    def get_payment_method(self):
        if self.payment_method == "cash":
            return gettext("Naqd pul")
        elif self.payment_method == "card":
            return gettext("Plastik karta")

    @property
    def get_payment_status(self):
        if self.payment_status == "paid":
            return gettext("To'langan")
        elif self.payment_status == core_models.CONSTANTS.DOC_ORDER_PAYMENT_STATUS.partial_paid:
            return gettext("Qisman to'langan")
        elif self.payment_status == core_models.CONSTANTS.DOC_ORDER_PAYMENT_STATUS.debt:
            return gettext("Qarzga olingan")
        else:
            return gettext("Muddati o'tgan")

    def check_payment_status(self):
        if self.due_date and timezone.now().date() > self.due_date:
            self.payment_status = "overdue"
            self.save()

    def save(self, *args, **kwargs):
        if self.paid_amount is None:
            self.paid_amount = Decimal("0")
        if self.paid_amount == 0:
            self.payment_status = "debt"
        elif self.paid_amount == self.total_sum:
            self.payment_status = "paid"
        elif 0 < self.paid_amount < self.total_sum:
            self.payment_status = "partial_paid"
        if not self.waybill_number:
            last_waybill = (
                DocOrder.objects.filter(waybill_number__startswith="YX-")
                .order_by("-id")
                .values_list("waybill_number", flat=True)
                .first()
            )
            try:
                last_number = int(last_waybill.split("-")[-1]) if last_waybill else 0
            except (ValueError, AttributeError):
                last_number = 0
            self.waybill_number = f"YX-{last_number + 1:04d}"
        super().save(*args, **kwargs)

    def calculate_total_sum(self):
        items = self.items.all()
        total_sum = 0
        for item in items:
            total_sum += item.sale_sum
        self.total_sum = total_sum
        self.save()

    def calculation(self):
        """
        Deprecated: use src.services.doc_order_service.DocOrderService.complete_order().

        Kept for backward compatibility with legacy code paths.
        """
        if self.is_completed:
            return
        if self.status != core_models.CONSTANTS.DOC_ORDER_STATUS.completed:
            return
        from src.services.doc_order_service import DocOrderService

        DocOrderService.complete_order(self)

    @property
    def get_all_total_quantity(self):
        return sum([i.quantity for i in self.items.all()])

    class Meta:
        db_table = 'doc_orders'
        ordering = ['-id']
        verbose_name = 'Document Order'
        verbose_name_plural = 'Document Orders'


class DocOrderItem(core_models.BaseModel):
    doc_order = models.ForeignKey(DocOrder, on_delete=models.CASCADE, null=True, blank=True, related_name='items')
    category = models.ForeignKey(core_models.ProductCategory, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='doc_order_items')
    product = models.ForeignKey("Warehouse", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='doc_order_items')
    quantity = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    sale_price = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    sale_sum = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)

    def __str__(self):
        return f"{self.id} {self.doc_order} item"

    def save(self, *args, **kwargs):
        if self.product is None:
            raise ValidationError(gettext("Mahsulot tanlanmagan."))
        self.category = self.product.product.category
        if self._state.adding or not self.pk:
            product_changed = True
        else:
            old_product_id = DocOrderItem.objects.filter(pk=self.pk).values_list("product_id", flat=True).first()
            product_changed = old_product_id != self.product_id
        if product_changed:
            self.sale_price = self.product.sell_price
        self.sale_sum = self.quantity * self.sale_price
        super().save(*args, **kwargs)

    class Meta:
        db_table = 'doc_order_items'
        verbose_name = 'Document Order Item'
        verbose_name_plural = 'Document Order Items'
        constraints = [
            models.UniqueConstraint(fields=["doc_order", "product"], name="uniq_doc_order_item_product"),
        ]
