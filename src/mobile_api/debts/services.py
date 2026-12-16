from __future__ import annotations

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from rest_framework.exceptions import ValidationError

import src.core.models as core_models
import src.documents.models as doc_models
from src.mobile_api.debts.models import CustomerDebtPayment, DebtAdjustment

logger = logging.getLogger(__name__)
TWO_PLACES = Decimal("0.01")


def q(value: Decimal) -> Decimal:
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def ensure_customer_debt(customer_id: int) -> core_models.CustomerDebt:
    customer_debt = (
        core_models.CustomerDebt.objects.select_for_update()
        .filter(customer_id=customer_id)
        .order_by("id")
        .first()
    )
    if customer_debt:
        return customer_debt
    return core_models.CustomerDebt.objects.create(customer_id=customer_id, total_debt=Decimal("0.00"))


def sum_order_debt(customer_id: int) -> Decimal:
    value = (
        doc_models.DocOrder.objects.filter(customer_id=customer_id, is_completed=True)
        .aggregate(total=Coalesce(Sum("debt_amount"), Decimal("0.00")))
        .get("total")
    )
    return q(value or Decimal("0.00"))


def sum_adjustments(customer_id: int) -> Decimal:
    value = (
        DebtAdjustment.objects.filter(customer_id=customer_id)
        .aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))
        .get("total")
    )
    return q(value or Decimal("0.00"))


def sum_manual_debts(customer_id: int) -> Decimal:
    """Debts written by hand on the web (CustomerManualDebt); without them the sync would erase them."""
    value = (
        core_models.CustomerManualDebt.objects.filter(customer_id=customer_id)
        .aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))
        .get("total")
    )
    return q(value or Decimal("0.00"))


def sync_customer_debt(customer: core_models.Customer | int, *,
                       log_if_mismatch: bool = True) -> core_models.CustomerDebt:
    customer_id = customer.id if isinstance(customer, core_models.Customer) else int(customer)
    customer_obj = customer if isinstance(customer, core_models.Customer) else core_models.Customer.objects.get(
        pk=customer_id)

    customer_debt = ensure_customer_debt(customer_id)
    new_total = q(sum_order_debt(customer_id) + sum_adjustments(customer_id) + sum_manual_debts(customer_id))
    current_total = q(Decimal(customer_debt.total_debt or 0))

    if log_if_mismatch and current_total != new_total:
        logger.info("Debt auto-synced for customer %s", customer_obj.id)

    customer_debt.total_debt = new_total
    customer_debt.save(update_fields=["total_debt"])
    return customer_debt


class MobileDebtService:
    @staticmethod
    @transaction.atomic
    def create_payment(*, customer_id: int, amount: Decimal, user=None) -> CustomerDebtPayment:
        if amount <= 0:
            raise ValidationError({"amount": ["amount must be greater than 0."]})

        if not core_models.Customer.objects.filter(pk=customer_id).exists():
            raise ValidationError({"customer_id": ["Customer not found."]})

        customer = core_models.Customer.objects.get(pk=customer_id)
        customer_debt = sync_customer_debt(customer)
        current_total_debt = q(Decimal(customer_debt.total_debt or 0))
        if current_total_debt <= 0:
            raise ValidationError({"amount": ["Customer has no debt to pay."]})

        orders = (
            doc_models.DocOrder.objects.select_for_update()
            .filter(customer_id=customer_id, debt_amount__gt=0, is_completed=True)
            .order_by("added_at", "id")
        )
        orders_total = q(
            orders.aggregate(total=Coalesce(Sum("debt_amount"), Decimal("0.00"))).get("total")
            or Decimal("0.00")
        )
        if orders_total <= 0:
            payment = CustomerDebtPayment.objects.create(
                customer_id=customer_id,
                amount=amount,
                created_by=user,
            )

            customer_debt.total_debt = q(current_total_debt - amount)
            customer_debt.save(update_fields=["total_debt"])

            return payment

        remaining = q(min(Decimal(amount), current_total_debt, orders_total))
        if remaining <= 0:
            raise ValidationError({"amount": ["Nothing to apply."]})

        updated_orders = []
        to_apply = remaining
        for order in orders:
            if to_apply <= 0:
                break
            order_debt = q(Decimal(order.debt_amount or 0))
            if order_debt <= 0:
                continue
            part = order_debt if to_apply >= order_debt else to_apply
            order.debt_amount = q(order_debt - part)
            updated_orders.append(order)
            to_apply = q(to_apply - part)

        applied = q(remaining - to_apply)
        if applied <= 0:
            raise ValidationError({"amount": ["Nothing was applied."]})

        doc_models.DocOrder.objects.bulk_update(updated_orders, ["debt_amount"])

        payment = CustomerDebtPayment.objects.create(
            customer_id=customer_id,
            amount=applied,
            created_by=user,
        )

        customer_debt.total_debt = q(current_total_debt - applied)
        customer_debt.save(update_fields=["total_debt"])
        return payment

    @staticmethod
    @transaction.atomic
    def delete_payment(*, payment_id: int):
        payment = (
            CustomerDebtPayment.objects.select_for_update()
            .select_related("customer")
            .filter(pk=payment_id)
            .first()
        )
        if not payment:
            raise ValidationError({"payment_id": ["Payment not found."]})

        customer_id = payment.customer_id
        amount = q(Decimal(payment.amount or 0))
        if amount <= 0:
            raise ValidationError({"payment_id": ["Invalid payment amount."]})

        customer = payment.customer
        customer_debt = sync_customer_debt(customer)
        current_total_debt = q(Decimal(customer_debt.total_debt or 0))

        to_restore = amount
        orders = (
            doc_models.DocOrder.objects.select_for_update()
            .filter(customer_id=customer_id, is_completed=True)
            .order_by("-added_at", "-id")
        )

        updated_orders = []
        for order in orders:
            if to_restore <= 0:
                break
            max_debt = q(Decimal(order.total_sum or 0) - Decimal(order.paid_amount or 0))
            if max_debt < 0:
                max_debt = Decimal("0.00")

            current_debt = q(Decimal(order.debt_amount or 0))
            capacity = q(max_debt - current_debt)
            if capacity <= 0:
                continue

            part = capacity if to_restore >= capacity else to_restore
            order.debt_amount = q(current_debt + part)
            updated_orders.append(order)
            to_restore = q(to_restore - part)

        if to_restore > 0:
            raise ValidationError({"detail": "Cannot rollback this payment with current orders state."})

        doc_models.DocOrder.objects.bulk_update(updated_orders, ["debt_amount"])

        customer_debt.total_debt = q(current_total_debt + amount)
        customer_debt.save(update_fields=["total_debt"])

        payment.delete()

    @staticmethod
    @transaction.atomic
    def create_adjustment(*, customer_id: int, amount: Decimal, comment: str, user=None) -> DebtAdjustment:
        if amount == 0:
            raise ValidationError({"amount": ["amount cannot be 0."]})

        comment = (comment or "").strip()
        if not comment:
            raise ValidationError({"comment": ["comment is required."]})

        if not core_models.Customer.objects.filter(pk=customer_id).exists():
            raise ValidationError({"customer_id": ["Customer not found."]})

        customer = core_models.Customer.objects.get(pk=customer_id)

        customer_debt = sync_customer_debt(customer)
        current_total_debt = q(Decimal(customer_debt.total_debt or 0))

        new_total = q(Decimal(amount))

        if new_total < 0:
            raise ValidationError({"amount": ["total_debt cannot be negative."]})

        difference = q(new_total - current_total_debt)

        if difference == 0:
            raise ValidationError({"amount": ["No change in debt."]})

        adjustment = DebtAdjustment.objects.create(
            customer_id=customer_id,
            amount=difference,
            comment=comment,
            created_by=user,
        )

        # 🔥 ASOSIY QARZNI YANGILAYMIZ (REPLACE)
        customer_debt.total_debt = new_total
        customer_debt.save(update_fields=["total_debt"])

        return adjustment
