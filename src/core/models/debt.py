from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

import src.core.models.base as core_models
import src.core.models.contants as constants


class CustomerDebt(core_models.BaseModel):
    customer = models.ForeignKey("Customer", on_delete=models.CASCADE, related_name='debts')
    total_debt = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text="Mijozning jami qarzi (so'm). 100 million so'mdan katta qiymatlar ham saqlanadi.",
    )

    def __str__(self):
        return f"{self.customer.get_full_name} - {self.total_debt}"

    class Meta:
        db_table = 'customer_debts'
        app_label = 'core'
        verbose_name = 'Customer Debt'
        verbose_name_plural = 'Customer Debts'


class CustomerManualDebt(core_models.BaseModel):
    """Debt written by hand (goods taken on credit outside a sales order). Every row adds its amount to
    CustomerDebt.total_debt; create/update/delete go through src/services/manual_debt.py so the balance stays right."""

    customer = models.ForeignKey(
        "Customer",
        on_delete=models.PROTECT,
        related_name="manual_debts",
        verbose_name="Haridor",
        help_text="Qarz qaysi haridorga yoziladi.",
    )
    amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        verbose_name="Qarz summasi",
        help_text="Qo'lda qo'shiladigan qarz summasi (so'm). 0 dan katta bo'lishi shart.",
    )
    debt_date = models.DateField(
        verbose_name="Sana",
        help_text="Mahsulot qarzga olingan sana. Majburiy.",
    )
    note = models.CharField(
        max_length=500,
        verbose_name="Izoh",
        help_text="Nima olingani va qayerdan (masalan: zaryadlovchi, 2-do'kon).",
    )

    def __str__(self):
        return f"{self.customer.get_full_name} {self.debt_date:%d.%m.%Y} - {self.amount}"

    class Meta:
        db_table = "customer_manual_debts"
        app_label = "core"
        ordering = ["-debt_date", "-id"]
        verbose_name = "Qo'lda qo'shilgan qarz"
        verbose_name_plural = "Qo'lda qo'shilgan qarzlar"
        indexes = [
            models.Index(fields=["customer", "-debt_date"], name="manual_debt_customer_date_idx"),
            models.Index(fields=["-debt_date"], name="manual_debt_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="manual_debt_amount_gt_0"),
        ]


class PaymentHistory(core_models.BaseModel):
    doc_order = models.ForeignKey("documents.DocOrder", on_delete=models.SET_NULL,
                                  related_name='payments', null=True, blank=True)
    customer = models.ForeignKey("Customer", on_delete=models.CASCADE, related_name='payment_history')
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    payment_type = models.CharField(max_length=20, choices=constants.CONSTANTS.PAYMENT_TYPE.CHOICES,
                                    null=True, blank=True)
    old_debt = models.BooleanField(default=False)
    source = models.CharField(
        max_length=10,
        choices=constants.CONSTANTS.PAYMENT_SOURCE.CHOICES,
        default=constants.CONSTANTS.PAYMENT_SOURCE.manual,
        db_index=True,
        help_text="Yozuv qayerdan paydo bo'lgan. Faqat qo'lda kiritilganlarini tahrirlash mumkin.",
    )

    def __str__(self):
        return f"{self.customer.get_full_name} {self.amount}"

    @property
    def can_edit_in_crm(self):
        return self.source == constants.CONSTANTS.PAYMENT_SOURCE.manual and not hasattr(self, "mobile_debt_payment")

    class Meta:
        db_table = 'payment_history'
        ordering = ('-id',)
        app_label = 'core'
        verbose_name = 'Payment History'
        verbose_name_plural = 'Payment History'


class OrganizationDebt(core_models.BaseModel):
    doc_purchase = models.OneToOneField(
        "documents.DocPurchase",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="organization_debt",
        help_text="Qaysi xarid bo'yicha qarz. Bo'sh bo'lsa — eski, xaridga bog'lanmagan qoldiq.",
    )
    debt_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    receivable_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)

    def __str__(self):
        return f"{self.debt_amount} {self.updated_at.strftime('%d.%m.%Y %H:%M')}"

    class Meta:
        db_table = 'organization_debts'
        ordering = ('-id',)
        app_label = 'core'
        verbose_name = 'Organization Debt'
        verbose_name_plural = 'Organization Debts'


class OrganizationPaymentHistory(core_models.BaseModel):
    doc_purchase = models.ForeignKey("documents.DocPurchase", on_delete=models.CASCADE,
                                     related_name='organization_payment_history', null=True, blank=True)
    amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    payment_type = models.CharField(max_length=20, choices=constants.CONSTANTS.PAYMENT_TYPE.CHOICES,
                                    null=True, blank=True)
    source = models.CharField(
        max_length=10,
        choices=constants.CONSTANTS.ORGANIZATION_PAYMENT_SOURCE.CHOICES,
        default=constants.CONSTANTS.ORGANIZATION_PAYMENT_SOURCE.manual,
        db_index=True,
        help_text="Yozuv qayerdan paydo bo'lgan. Faqat qo'lda kiritilganlarini tahrirlash mumkin.",
    )

    def __str__(self):
        return f"{self.amount} {self.payment_type} {self.added_at.strftime('%d.%m.%Y %H:%M')}"

    class Meta:
        db_table = 'organization_payment_history'
        ordering = ('-id',)
        app_label = 'core'
        verbose_name = 'Organization Payment History'
        verbose_name_plural = 'Organization Payment History'
