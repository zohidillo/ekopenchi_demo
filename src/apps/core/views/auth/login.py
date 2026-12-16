from django.contrib import messages
from django.conf import settings
from django.utils.formats import number_format
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_not_required

from decimal import Decimal

from django.utils import timezone
from django.db.models.functions import Coalesce
from django.db.models import Sum, F, Count, Case, When, IntegerField, Q

import src.apps.core.forms as forms
from src.apps.core.forms.auth.login import LOGIN_ERROR
import src.core.models as core_models
import src.documents.models as document_models
from src.services.daily_summary import daily_summary, day_bounds


LOW_STOCK_LIMIT = 5


def home(request):
    today = timezone.localdate()
    demo = getattr(settings, "ERP_DEMO", False)
    constants = core_models.CONSTANTS

    # Barcha DocOrder-lar faqat kerakli ustunlar bilan
    doc_order = document_models.DocOrder.objects.filter(
        added_at__year=today.year
    ).select_related("customer")

    if demo:
        year_start, _ = day_bounds(today.replace(month=1, day=1))
        _, end = day_bounds(today)
        year_filter = {"completed_at__gte": year_start, "completed_at__lt": end}
        return_filter = {**year_filter, "returned": True}
    else:
        year_filter = return_filter = {"added_at__year": today.year}

    total_sums = document_models.DocOrder.objects.filter(
        status=constants.DOC_ORDER_STATUS.completed, **year_filter,
    ).aggregate(sold=Sum("total_sum"), paid=Sum("paid_amount"))
    total_sold_sum = total_sums["sold"] or 0
    if demo:
        total_paid_sum = core_models.PaymentHistory.objects.filter(
            payment_type=constants.PAYMENT_TYPE.payment,
            source__in=[constants.PAYMENT_SOURCE.sale, constants.PAYMENT_SOURCE.manual],
            added_at__gte=year_start, added_at__lt=end,
        ).aggregate(total=Sum("amount"))["total"] or 0
    else:
        total_paid_sum = total_sums["paid"] or 0

    total_order_return_sum = document_models.DocOrderReturn.objects.filter(
        **return_filter,
    ).aggregate(total=Sum("total_sum"))["total"] or 0
    total_purchase_sum = document_models.DocPurchase.objects.filter(
        status=constants.DOC_PURCHASE_STATUS.completed, **year_filter,
    ).aggregate(total=Sum("total_purchase_sum"))["total"] or 0

    # Qarzdorliklar
    total_debt = core_models.CustomerDebt.objects.aggregate(
        debts=Sum("total_debt")
    )["debts"] or 0

    organization_debt = core_models.OrganizationDebt.objects.aggregate(
        debt=Coalesce(Sum("debt_amount"), Decimal("0")),
        receivable=Coalesce(Sum("receivable_amount"), Decimal("0")),
    )["debt"]

    # Buyurtmalar va mijozlar statistikasi
    order_stats = document_models.DocOrder.objects.aggregate(
        count_orders=Count("id"),
        count_orders_pending=Count(
            Case(When(status="pending", then=1), output_field=IntegerField())
        )
    )
    count_orders = order_stats["count_orders"]
    count_orders_pending = order_stats["count_orders_pending"]
    count_customer = core_models.Customer.objects.count()

    # Bugungi ko'rsatkichlar: bitta manba — src/services/daily_summary.py (Telegram hisobot ham shuni ishlatadi).
    # Kassaga bugun kelgan pul = sotuvda to'langan + keyin undirilgan qarz (PaymentHistory), DocOrder.paid_amount emas.
    local_today = today
    summary = daily_summary(local_today)
    completed = core_models.CONSTANTS.DOC_ORDER_STATUS.completed
    overdue_orders_count = document_models.DocOrder.objects.filter(
        status=completed, due_date__lt=local_today, paid_amount__lt=F("total_sum")).count()
    stock_stats = document_models.Warehouse.objects.aggregate(
        total_price=Sum(F("quantity") * F("sell_price")),
        stock_count=Count("id"),
        low_stock_count=Count("id", filter=Q(quantity__lte=LOW_STOCK_LIMIT)),
    )

    # Eng kam mahsulotlar
    by_stock = document_models.Warehouse.objects.select_related("product", "product__measurement", "product__category").order_by("quantity", "pk")
    little_of_products = by_stock[:10]

    total_product_price = stock_stats["total_price"] or 0

    def money(value):
        if demo:
            return number_format(value, decimal_pos=2, force_grouping=True)
        return f"{value:,.2f}"

    context = {
        "today": local_today,
        "low_stock_limit": LOW_STOCK_LIMIT,
        "today_orders": summary.orders_count,
        "today_sold_sum": money(summary.sold_sum),
        "today_paid_sum": money(summary.paid_total),
        "today_returns_sum": money(summary.returns_sum),
        "today_returns_count": summary.returns_count,
        "today_returns_refund_sum": money(summary.returns_refund_sum),
        "overdue_orders_count": overdue_orders_count,
        "low_stock_count": stock_stats["low_stock_count"],
        "total_purchase_sum": money(total_purchase_sum),
        "total_sold_sum": money(total_sold_sum),
        "total_paid_sum": money(total_paid_sum),
        "organization_debt": money(organization_debt),
        "total_order_return_sum": money(total_order_return_sum),
        "total_debt": money(total_debt),
        "total_product_price": money(total_product_price),
        "count_customers": f"{count_customer}",
        "count_orders": f"{count_orders}",
        "count_orders_pending": f"{count_orders_pending}",
        "last_orders": list(doc_order[:11]),
        "little_of_products": little_of_products,
    }
    if demo:
        day_start, day_end = day_bounds(today)
        context["today_returned_products"] = document_models.DocOrderReturnItem.objects.filter(
            product__isnull=False, return_order__returned=True, return_order__completed_at__gte=day_start,
            return_order__completed_at__lt=day_end,
        ).values("product_id").distinct().count()
        sales = document_models.DocOrder.objects.select_related("customer").order_by("-added_at", "-pk")[:7]
        purchases = document_models.DocPurchase.objects.order_by("-added_at", "-pk")[:7]
        payments = core_models.PaymentHistory.objects.filter(
            payment_type=core_models.CONSTANTS.PAYMENT_TYPE.payment,
            source=core_models.CONSTANTS.PAYMENT_SOURCE.manual,
        ).select_related("customer").order_by("-added_at", "-pk")[:7]
        operations = [
            (kind, item)
            for kind, items in (("sale", sales), ("purchase", purchases), ("payment", payments))
            for item in items
        ]
        context["recent_operations"] = sorted(operations, key=lambda entry: entry[1].added_at, reverse=True)[:7]
        context["stock_count"] = stock_stats["stock_count"]

    return render(request, "pages/dashboard.html", context)


@login_not_required
def custom_login_view(request):
    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        form = forms.CustomLoginForm(request=request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(request, username=username,
                                password=password)  # Foydalanuvchini autentifikatsiya qilish
            if user is not None:
                login(request, user)  # no "logged in" toast: the dashboard itself says it
                return redirect('home')
            else:
                messages.error(request, LOGIN_ERROR)
        elif not getattr(request, "axes_locked_out", False):  # a lockout gets its own message (lockout.py)
            messages.error(request, LOGIN_ERROR)

    else:
        form = forms.CustomLoginForm()

    return render(request, 'auth/login.html', {'form': form})
