from calendar import monthrange
from datetime import timedelta

from django.conf import settings
from django.db.models import Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.http import Http404
from django.utils import formats, timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from src.core.models import CONSTANTS, PaymentHistory
from src.documents.models import DocOrder
from src.services.daily_summary import day_bounds


def month_starts(today, count):
    month = today.replace(day=1)
    starts = [month]
    for _ in range(count - 1):
        month = (month - timedelta(days=1)).replace(day=1)
        starts.append(month)
    return starts[::-1]


def sum_by_period(query, timestamp, amount, period):
    by_date = TruncMonth(timestamp) if period == "months" else TruncDate(timestamp)
    rows = query.annotate(period=by_date).values("period").annotate(total=Sum(amount)).order_by("period")
    return {
        row["period"].date() if period == "months" else row["period"]: float(row["total"])
        for row in rows
    }


class PortfolioTrendAPIView(APIView):
    """Completed sales and actual cash receipts, grouped by their own dates."""

    def get(self, request, period):
        if not getattr(settings, "ERP_DEMO", False) or period not in {"days", "months", "calendar-month", "calendar-year"}:
            raise Http404
        today = timezone.localdate()
        if period in {"months", "calendar-year"}:
            bucket = "months"
            if period == "calendar-year":
                starts = [today.replace(month=month, day=1) for month in range(1, 13)]
            else:
                starts = month_starts(today, 7)
            labels = [formats.date_format(day, "M Y") for day in starts]
        else:
            bucket = "days"
            if period == "calendar-month":
                starts = [today.replace(day=day) for day in range(1, monthrange(today.year, today.month)[1] + 1)]
            else:
                starts = [today - timedelta(days=i) for i in range(29, -1, -1)]
            labels = [formats.date_format(day, "d.m") for day in starts]
        start, _ = day_bounds(starts[0])
        _, end = day_bounds(today)
        sales = sum_by_period(
            DocOrder.objects.filter(status=CONSTANTS.DOC_ORDER_STATUS.completed, completed_at__gte=start, completed_at__lt=end),
            "completed_at", "total_sum", bucket,
        )
        receipts = sum_by_period(
            PaymentHistory.objects.filter(
                payment_type=CONSTANTS.PAYMENT_TYPE.payment,
                source__in=[CONSTANTS.PAYMENT_SOURCE.sale, CONSTANTS.PAYMENT_SOURCE.manual],
                added_at__gte=start, added_at__lt=end,
            ),
            "added_at", "amount", bucket,
        )
        return Response([{
            bucket: labels,
            "sales": [sales.get(day, 0) for day in starts],
            "payments": [receipts.get(day, 0) for day in starts],
        }])
