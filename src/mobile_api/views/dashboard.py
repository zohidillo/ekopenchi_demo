from decimal import Decimal
from django.conf import settings
from rest_framework.exceptions import ValidationError
from django.utils import timezone
from django.db.models import Sum, DecimalField
from django.db.models.functions import Coalesce, TruncDate
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

import src.documents.models as doc_models
import src.core.models as core_models
from src.mobile_api.debts.models import CustomerDebtPayment


ZERO = Decimal("0.00")


class DashboardAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        demo = getattr(settings, "ERP_DEMO", False)
        today = timezone.localdate() if demo else timezone.now().date()
        try:
            year = int(request.query_params.get("year", today.year))
            month = int(request.query_params.get("month", today.month))
        except (TypeError, ValueError):
            raise ValidationError("year and month must be integers.")
        if not 1 <= year <= 9999 or not 1 <= month <= 12:
            raise ValidationError("year and month are out of range.")

        timestamp = "completed_at" if demo else "added_at"
        orders = doc_models.DocOrder.objects.all()
        if demo:
            orders = orders.filter(is_completed=True)
        monthly_orders = orders.filter(**{f"{timestamp}__year": year, f"{timestamp}__month": month})
        today_orders = orders.filter(**{f"{timestamp}__date": today})

        # 💰 OYLIK SAVDO
        monthly_sales = monthly_orders.aggregate(
            total=Coalesce(
                Sum("total_sum"),
                ZERO,
                output_field=DecimalField()
            )
        )["total"]

        # 💰 BUGUNGI SAVDO
        today_sales = today_orders.aggregate(
            total=Coalesce(
                Sum("total_sum"),
                ZERO,
                output_field=DecimalField()
            )
        )["total"]

        # 💳 BUGUNGI QARZGA KETGAN
        today_debt_sales = today_orders.aggregate(
            total=Coalesce(
                Sum("debt_amount"),
                ZERO,
                output_field=DecimalField()
            )
        )["total"]

        # 💳 UMUMIY QARZ
        total_debt = core_models.CustomerDebt.objects.aggregate(
            total=Coalesce(
                Sum("total_debt"),
                ZERO,
                output_field=DecimalField()
            )
        )["total"]

        # 💸 BUGUN UNDIRILGAN
        payment_rows = CustomerDebtPayment.objects.filter(created_at__date=today)
        if demo:
            payment_rows = core_models.PaymentHistory.objects.filter(
                added_at__date=today,
                payment_type=core_models.CONSTANTS.PAYMENT_TYPE.payment,
                source=core_models.CONSTANTS.PAYMENT_SOURCE.manual,
            )
        today_payments = payment_rows.aggregate(
            total=Coalesce(
                Sum("amount"),
                ZERO,
                output_field=DecimalField()
            )
        )["total"]

        # 📈 KUNLIK SAVDO (LINE CHART)
        daily_sales = (
            monthly_orders
            .annotate(day=TruncDate(timestamp))
            .values("day")
            .annotate(
                total=Coalesce(
                    Sum("total_sum"),
                    ZERO,
                    output_field=DecimalField()
                )
            )
            .order_by("day")
        )

        daily_sales_data = [
            {
                "date": i["day"],
                "total": i["total"]
            }
            for i in daily_sales
        ]

        # 🥧 CATEGORY BO‘YICHA SOTUV
        category_sales = (
            doc_models.DocOrderItem.objects
            .filter(doc_order__in=monthly_orders)
            .values("category__name")
            .annotate(
                total_quantity=Coalesce(
                    Sum("quantity"),
                    ZERO,
                    output_field=DecimalField()
                )
            )
            .order_by("-total_quantity")
        )

        category_data = [
            {
                "category": i["category__name"] or "Noma'lum",
                "quantity": i["total_quantity"]
            }
            for i in category_sales
        ]

        return Response({
            "monthly_sales": monthly_sales,
            "today_sales": today_sales,
            "today_debt_sales": today_debt_sales,
            "total_debt": total_debt,
            "today_payments": today_payments,
            "daily_sales": daily_sales_data,
            "category_sales": category_data,
        })