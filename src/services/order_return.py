from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models


def sale_time_paid(order_id):
    """What was paid when the order was completed: its PaymentHistory "payment" rows with source "sale"
    (complete_order writes one even for 0). None when the order has no such row (completed by old code)."""
    rows = core_models.PaymentHistory.objects.filter(
        doc_order_id=order_id, source=core_models.CONSTANTS.PAYMENT_SOURCE.sale,
        payment_type=core_models.CONSTANTS.PAYMENT_TYPE.payment,
    )
    if not rows.exists():
        return None
    return rows.aggregate(total=Sum("amount"))["total"] or Decimal("0")


def debt_at_sale(total_sum, paid_at_sale) -> Decimal:
    """The unpaid part of the (possibly reduced) order: total − paid at sale, never below 0 nor above the total."""
    total = Decimal(total_sum or 0)
    return min(total, max(Decimal("0"), total - Decimal(paid_at_sale or 0)))


def recalculate_order_return(order_return):
    """Totals of a return from its saved lines: total_sum and return_amount (not saved here)."""
    total_sum = 0
    for item in order_return.items.all():
        total_sum += item.sold_price_sum
    order_return.total_sum = total_sum
    order_return.calculate_return_amount()


@transaction.atomic
def complete_order_return(order_return, user=None):
    """
    Completes a sales return: stock back to the warehouse, the order's lines and sums reduced, the customer's
    debt lowered (DocOrderReturn.fix_amounts(), unchanged), then completed_at is set and the order's debt_amount is
    recalculated for the reduced total. Used by the create and the update page.

    - the return and the rows it touches are locked with select_for_update();
    - idempotent: a return that is already returned is left as it is;
    - errors are ValidationError with Uzbek messages (a line error carries .warehouse_id).
    Returns the saved return.
    """
    order_return = (
        doc_models.DocOrderReturn.objects.select_for_update(of=("self",))
        .select_related("doc_order")
        .get(pk=order_return.pk)
    )
    if order_return.returned:
        return order_return

    order_id = order_return.doc_order_id
    old_total, old_debt = doc_models.DocOrder.objects.select_for_update().filter(pk=order_id).values_list(
        "total_sum", "debt_amount").first() or (Decimal("0"), Decimal("0"))

    order_return.status = core_models.CONSTANTS.DOC_ORDER_RETURN_STATUS.completed
    recalculate_order_return(order_return)
    order_return.fix_amounts()
    order_return.completed_at = timezone.now()
    if user is not None:
        order_return.modified_by = user
    order_return.save()

    # fix_amounts() lowers the order's total_sum; its debt_amount ("Qarzga" of the daily report) must follow:
    # the unpaid part of what is left, measured against the money paid at the sale
    paid = sale_time_paid(order_id)
    if paid is None:  # no sale row: what was paid at the sale is the old total minus the old debt
        paid = max(Decimal("0"), Decimal(old_total or 0) - Decimal(old_debt or 0))
    new_total = doc_models.DocOrder.objects.filter(pk=order_id).values_list("total_sum", flat=True).first()
    doc_models.DocOrder.objects.filter(pk=order_id).update(debt_amount=debt_at_sale(new_total, paid))

    from src.services.telegram_bot.customer_notify import on_return_completed

    on_return_completed(order_return, user=user)  # the customer's Telegram, numbers after the return
    return order_return
