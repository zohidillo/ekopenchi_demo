"""The numbers of one local day (Asia/Tashkent) — one source for the dashboard "Bugun" row, the 23:00 Telegram
report and the bot's "📊 Bugungi hisobot" button.

Every number goes by the moment a document was COMPLETED, not created: a draft made on the 22nd and completed on the
23rd is the 23rd's sale, together with its money. (a day is [00:00, next day 00:00) in settings.TIME_ZONE)
- purchased_sum      — DocPurchase with status "completed", by completed_at (set when it is written to the
                       warehouse), sum of total_purchase_sum;
- sold_sum, orders_count — DocOrder with status "completed", by completed_at (set by DocOrderService.complete_order),
                       sum of total_sum / count;
- sold_on_debt_sum   — the same orders, sum of debt_amount (the unpaid part fixed at completion by
                       DocOrderService.complete_order; later payments do not change it);
- paid_cash_sum / paid_card_sum — money received AT SALE TIME that day: PaymentHistory rows of type "payment",
                       source "sale" (written by complete_order at the completion moment), split by the order's payment_method ("card" -> card, anything else -> cash);
- debt_collected_sum — money received LATER against debts that day: PaymentHistory type "payment", source
                       "manual" (payments for an order and "Eski qarz" payments alike);
- paid_total         — paid_cash_sum + paid_card_sum + debt_collected_sum = the dashboard's "today's cash".
- returns_sum, returns_count — DocOrderReturn completed that day (returned, by completed_at): sum of total_sum / count;
  of it returns_refund_sum — money given back to the customer (return_amount: the part the customer had already
  paid beyond the order's unpaid balance) and returns_debt_sum — the part taken off the customer's debt
  (= total_sum − return_amount; the same amount fix_amounts() writes as PaymentHistory with source "return", which
  is a debt write-off, not money paid out).
DocOrder.paid_amount is never summed: the sale-time payment already is a PaymentHistory row, so nothing is
counted twice. Rows with source "return" are not income.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models

ZERO = Decimal("0")
C = core_models.CONSTANTS


@dataclass(frozen=True)
class DailySummary:
    day: date
    purchased_sum: Decimal
    sold_sum: Decimal
    sold_on_debt_sum: Decimal
    paid_cash_sum: Decimal
    paid_card_sum: Decimal
    debt_collected_sum: Decimal
    orders_count: int
    returns_sum: Decimal = ZERO
    returns_count: int = 0
    returns_refund_sum: Decimal = ZERO

    @property
    def returns_debt_sum(self) -> Decimal:
        return self.returns_sum - self.returns_refund_sum

    @property
    def paid_total(self) -> Decimal:
        return self.paid_cash_sum + self.paid_card_sum + self.debt_collected_sum


def day_bounds(day: date) -> tuple[datetime, datetime]:
    """Aware [start, end) of a local day."""
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min), tz)
    return start, end


def _money(expression, **kwargs):
    return Coalesce(Sum(expression, **kwargs), ZERO)


def daily_summary(day: date) -> DailySummary:
    """Four aggregate queries: purchases, orders, payments, returns."""
    start, end = day_bounds(day)
    in_day = {"added_at__gte": start, "added_at__lt": end}
    completed_in_day = {"completed_at__gte": start, "completed_at__lt": end}

    purchased = doc_models.DocPurchase.objects.filter(
        status=C.DOC_PURCHASE_STATUS.completed, **completed_in_day,
    ).aggregate(total=_money("total_purchase_sum"))["total"]

    orders = doc_models.DocOrder.objects.filter(status=C.DOC_ORDER_STATUS.completed, **completed_in_day).aggregate(
        count=Count("id"), sold=_money("total_sum"), on_debt=_money("debt_amount"),
    )

    card = Q(doc_order__payment_method=C.DOC_ORDER_PAYMENT_METHOD.card)
    at_sale = Q(source=C.PAYMENT_SOURCE.sale)
    payments = core_models.PaymentHistory.objects.filter(
        payment_type=C.PAYMENT_TYPE.payment,
        source__in=[C.PAYMENT_SOURCE.sale, C.PAYMENT_SOURCE.manual],
        **in_day,
    ).aggregate(
        card=_money("amount", filter=at_sale & card),
        cash=_money("amount", filter=at_sale & ~card),
        collected=_money("amount", filter=Q(source=C.PAYMENT_SOURCE.manual)),
    )
    returns = doc_models.DocOrderReturn.objects.filter(returned=True, **completed_in_day).aggregate(
        count=Count("id"), total=_money("total_sum"), refund=_money("return_amount"),
    )
    return DailySummary(
        day=day,
        purchased_sum=purchased,
        sold_sum=orders["sold"],
        sold_on_debt_sum=orders["on_debt"],
        paid_cash_sum=payments["cash"],
        paid_card_sum=payments["card"],
        debt_collected_sum=payments["collected"],
        orders_count=orders["count"],
        returns_sum=returns["total"],
        returns_count=returns["count"],
        returns_refund_sum=returns["refund"],
    )


def format_sum(value) -> str:
    """1250000 -> "1 250 000", 1250000.5 -> "1 250 000.50": spaces between thousands, no ".00"."""
    value = Decimal(value or 0)
    if value == value.to_integral_value():
        return f"{value:,.0f}".replace(",", " ")
    return f"{value:,.2f}".replace(",", " ")


def has_card_payments() -> bool:
    """The project records card payments (DocOrder.payment_method "card"), so the report shows a "Karta" line."""
    return any(value == C.DOC_ORDER_PAYMENT_METHOD.card for value, _ in C.DOC_ORDER_PAYMENT_METHOD.CHOICES)


def format_daily_report(summary: DailySummary, *, late=False, so_far=False) -> str:
    """Plain text (no parse mode). Zero values are shown as "0 so'm" on purpose."""
    lines = [
        "📊 Kunlik hisobot",
        "",
        f"🛒 Sotib olindi: {format_sum(summary.purchased_sum)} so'm",
        f"💵 Sotildi: {format_sum(summary.sold_sum)} so'm ({summary.orders_count} ta buyurtma)",
        f"   • Naqd: {format_sum(summary.paid_cash_sum)} so'm",
    ]
    if has_card_payments():
        lines.append(f"   • Karta: {format_sum(summary.paid_card_sum)} so'm")
    lines += [
        f"   • Qarzga: {format_sum(summary.sold_on_debt_sum)} so'm",
        f"✅ Qarz undirildi: {format_sum(summary.debt_collected_sum)} so'm",
        f"↩️ Qaytarildi: {format_sum(summary.returns_sum)} so'm ({summary.returns_count} ta)",
        f"   • Pul qaytarildi: {format_sum(summary.returns_refund_sum)} so'm",
        f"   • Qarzdan ayirildi: {format_sum(summary.returns_debt_sum)} so'm",
        "",
    ]
    if late:
        lines.append("⏰ Kechikib yuborildi")
    lines.append(f"📅 {summary.day:%d.%m.%Y}" + (" (hozirgacha)" if so_far else ""))
    return "\n".join(lines)
