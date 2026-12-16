from decimal import Decimal

from django.db import transaction

import src.core.models as core_models


def get_locked_customer_debt(customer):
    """The customer's CustomerDebt row locked with select_for_update(); created with 0 when missing
    (same as DocOrderService.complete_order). Call inside transaction.atomic."""
    customer_debt = (
        core_models.CustomerDebt.objects.select_for_update()
        .filter(customer=customer)
        .order_by("id")
        .first()
    )
    if customer_debt is None:
        customer_debt = core_models.CustomerDebt.objects.create(customer=customer, total_debt=Decimal("0"))
    return customer_debt


@transaction.atomic
def create_manual_debt(*, customer, amount, debt_date, note, user) -> core_models.CustomerManualDebt:
    customer_debt = get_locked_customer_debt(customer)
    manual_debt = core_models.CustomerManualDebt.objects.create(
        customer=customer, amount=amount, debt_date=debt_date, note=note, created_by=user)
    customer_debt.total_debt = Decimal(customer_debt.total_debt or 0) + Decimal(amount)
    customer_debt.save()
    _notify(manual_debt, customer_debt.total_debt, added=True, user=user)
    return manual_debt


@transaction.atomic
def delete_manual_debt(*, manual_debt, user) -> Decimal:
    """Deletes the row and always subtracts its amount from the customer's total debt (no refusal:
    a wrong entry is deleted and added again). Returns the new total so the view can warn if it went below 0."""
    manual_debt = (
        core_models.CustomerManualDebt.objects.select_for_update()
        .select_related("customer")
        .get(pk=manual_debt.pk)
    )
    customer_debt = get_locked_customer_debt(manual_debt.customer)
    new_total = Decimal(customer_debt.total_debt or 0) - Decimal(manual_debt.amount)
    manual_debt.delete()
    customer_debt.total_debt = new_total
    customer_debt.save()
    _notify(manual_debt, new_total, added=False, user=user)
    return new_total


def _notify(manual_debt, total, *, added, user):
    """The customer's Telegram (queued in this transaction), with the balance right after the change."""
    from src.services.telegram_bot.customer_notify import on_manual_debt

    on_manual_debt(customer_id=manual_debt.customer_id, amount=manual_debt.amount, note=manual_debt.note,
                   debt_date=manual_debt.debt_date, total=total, added=added, user=user)
