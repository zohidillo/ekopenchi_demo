"""Why a customer's debt is what it is: one place for the numbers the customer bot shows.

CustomerDebt.total_debt is the balance. It grows with completed sales (the unpaid part) and manual debts, and shrinks
with payments (against an order, or "old debt" payments against manual / older debt) and returns (the part taken off
the debt). An order's unpaid part (total_sum − paid_amount) follows every one of these changes, so

    total = from_purchases + additional
    additional = (manual_added − old_debt_paid) + legacy

from_purchases — the unpaid parts of the customer's completed orders (only orders still owing, never below 0);
additional     — what open orders do not explain;
legacy         — debt that existed before the system or was entered another way (old code, the admin site...).
                 0 for a customer whose whole history went through this program.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from django.db.models import Case, Count, DecimalField, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce

import src.core.models as core_models
import src.documents.models as doc_models

ZERO = Decimal("0")
MONEY = DecimalField(max_digits=15, decimal_places=2)
ORDERS_PAGE_SIZE = 5
PAYMENTS_PAGE_SIZE = 10
MANUAL_DEBTS_PAGE_SIZE = 10


@dataclass(frozen=True)
class DebtBreakdown:
    total: Decimal
    from_purchases: Decimal
    open_orders_count: int
    manual_added: Decimal
    old_debt_paid: Decimal
    additional: Decimal
    legacy: Decimal
    last_payment_amount: Optional[Decimal] = None
    last_payment_at: Optional[object] = None

    @property
    def manual_left(self) -> Decimal:
        """Manual debt not paid yet (can be below 0 when a paid manual debt was deleted)."""
        return self.manual_added - self.old_debt_paid

    @property
    def overpaid(self) -> Decimal:
        """How much the shop owes the customer (a negative balance), else 0."""
        return -self.total if self.total < 0 else ZERO


def _sum(value) -> Decimal:
    return Decimal(value or 0)


def customer_total_debt(customer_id) -> Decimal:
    """The balance as everywhere else in the program: the first CustomerDebt row (0 when there is none)."""
    value = (core_models.CustomerDebt.objects.filter(customer_id=customer_id).order_by("id")
             .values_list("total_debt", flat=True).first())
    return _sum(value)


def _unpaid():
    return Case(When(total_sum__gt=F("paid_amount"), then=F("total_sum") - F("paid_amount")),
                default=Value(ZERO), output_field=MONEY)


def debt_breakdown(customer) -> DebtBreakdown:
    """Four aggregate queries and one row query, whatever the size of the history."""
    customer_id = getattr(customer, "pk", customer)
    total = customer_total_debt(customer_id)
    orders = doc_models.DocOrder.objects.filter(customer_id=customer_id, is_completed=True).aggregate(
        owing=Coalesce(Sum(_unpaid()), Value(ZERO), output_field=MONEY),
        open_count=Count("id", filter=Q(total_sum__gt=F("paid_amount"))),
    )
    manual_added = _sum(core_models.CustomerManualDebt.objects.filter(customer_id=customer_id)
                        .aggregate(total=Sum("amount"))["total"])
    old_debt_paid = _sum(core_models.PaymentHistory.objects.filter(
        customer_id=customer_id, payment_type=core_models.CONSTANTS.PAYMENT_TYPE.payment, old_debt=True,
    ).aggregate(total=Sum("amount"))["total"])
    last = debt_payments_queryset(customer_id).values_list("amount", "added_at").first()

    from_purchases = _sum(orders["owing"])
    additional = total - from_purchases
    return DebtBreakdown(
        total=total,
        from_purchases=from_purchases,
        open_orders_count=orders["open_count"] or 0,
        manual_added=manual_added,
        old_debt_paid=old_debt_paid,
        additional=additional,
        legacy=additional - (manual_added - old_debt_paid),
        last_payment_amount=last[0] if last else None,
        last_payment_at=last[1] if last else None,
    )


# ---------- pages ----------

@dataclass(frozen=True)
class Page:
    rows: list
    page: int
    pages: int
    total_count: int
    start: int  # number of the first row on this page (1-based)


def _page(qs, page, size) -> Page:
    total_count = qs.count()
    pages = max((total_count + size - 1) // size, 1)
    page = min(max(int(page or 1), 1), pages)
    start = (page - 1) * size
    return Page(list(qs[start:start + size]), page, pages, total_count, start + 1)


def customer_orders(customer, page=1, size=ORDERS_PAGE_SIZE, owing_only=False) -> Page:
    """Completed orders of the customer, newest first; owing_only keeps the ones still owing money."""
    customer_id = getattr(customer, "pk", customer)
    qs = doc_models.DocOrder.objects.filter(customer_id=customer_id, is_completed=True)
    if owing_only:
        qs = qs.filter(total_sum__gt=F("paid_amount"))
    qs = qs.order_by("-added_at", "-id").only("id", "waybill_number", "added_at", "total_sum", "paid_amount")
    return _page(qs, page, size)


def customer_open_orders(customer, page=1, size=ORDERS_PAGE_SIZE) -> Page:
    return customer_orders(customer, page, size, owing_only=True)


def debt_payments_queryset(customer_id):
    """Money the customer paid against the debt after the sale: "payment" rows written by hand (source "manual").
    Payments made at the sale itself are part of the sale and returns are not money paid."""
    return (core_models.PaymentHistory.objects
            .filter(customer_id=customer_id, payment_type=core_models.CONSTANTS.PAYMENT_TYPE.payment,
                    source=core_models.CONSTANTS.PAYMENT_SOURCE.manual)
            .order_by("-added_at", "-id"))


def customer_debt_payments(customer, page=1, size=PAYMENTS_PAGE_SIZE):
    """(Page of payments with .doc_order loaded, total paid)."""
    customer_id = getattr(customer, "pk", customer)
    qs = debt_payments_queryset(customer_id)
    total_paid = _sum(qs.aggregate(total=Sum("amount"))["total"])
    rows = qs.select_related("doc_order").only(
        "id", "amount", "added_at", "old_debt", "doc_order__id", "doc_order__waybill_number")
    return _page(rows, page, size), total_paid


def customer_manual_debts(customer, page=1, size=MANUAL_DEBTS_PAGE_SIZE) -> Page:
    customer_id = getattr(customer, "pk", customer)
    qs = (core_models.CustomerManualDebt.objects.filter(customer_id=customer_id)
          .order_by("-debt_date", "-id").only("id", "amount", "debt_date", "note"))
    return _page(qs, page, size)
