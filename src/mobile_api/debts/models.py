from django.db import models


class CustomerDebtPayment(models.Model):
    customer = models.ForeignKey("core.Customer", on_delete=models.CASCADE, related_name="mobile_debt_payments")
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    created_by = models.ForeignKey(
        "core.CustomUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mobile_debt_payments_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    ledger_entry = models.OneToOneField(
        "core.PaymentHistory", on_delete=models.CASCADE, null=True, blank=True,
        related_name="mobile_debt_payment",
    )

    class Meta:
        ordering = ["-id"]


class DebtPaymentAllocation(models.Model):
    payment = models.ForeignKey(CustomerDebtPayment, on_delete=models.CASCADE, related_name="allocations")
    order = models.ForeignKey("documents.DocOrder", on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=15, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["payment", "order"], name="mobile_debt_payment_order_unique"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="mobile_debt_allocation_positive"),
        ]


class DebtAdjustment(models.Model):
    customer = models.ForeignKey("core.Customer", on_delete=models.CASCADE, related_name="mobile_debt_adjustments")
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    comment = models.TextField()
    created_by = models.ForeignKey(
        "core.CustomUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mobile_debt_adjustments_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
