from django.conf import settings
from django.shortcuts import render

from django.utils import timezone
from django.utils.formats import number_format
import src.documents.models as models
import src.core.models as core_models
from django.db.models import Sum, Q, F, Count, DecimalField, Value
from django.db.models.functions import NullIf, TruncMonth


def get_quarter_data(data: models.DocOrder, key, date):
    quarter = (date.month - 1) // 3 + 1

    if quarter == 1:
        start_date = date.replace(month=1, day=1)
        end_date = date.replace(month=3, day=31)
    elif quarter == 2:
        start_date = date.replace(month=4, day=1)
        end_date = date.replace(month=6, day=30)
    elif quarter == 3:
        start_date = date.replace(month=7, day=1)
        end_date = date.replace(month=9, day=30)
    else:
        start_date = date.replace(month=10, day=1)
        end_date = date.replace(month=12, day=31)

    a = data.filter(added_at__date__range=(start_date, end_date)).aggregate(amount=Sum(f"{key}"))["amount"]
    return a


def get_month_report(date):
    purchase_report = (
        models.DocPurchaseItem.objects
        .filter(purchase_sum__gt=0, added_at__year=date.year)
        .annotate(month=TruncMonth('added_at'))
        .values('month')
        .annotate(total_purchase_quantity=Sum('quantity'), total_purchase=Sum("purchase_sum"))
        .order_by('month')
    )

    sales_report = (
        models.DocOrderItem.objects
        .filter(sale_sum__gt=0, added_at__year=date.year)
        .annotate(month=TruncMonth('added_at'))
        .values('month')
        .annotate(total_sale_quantity=Sum('quantity'), total_sale=Sum("sale_sum"))
        .order_by('month')
    )

    purchase_dict = {item['month']: item for item in purchase_report}
    sales_dict = {item['month']: item for item in sales_report}

    all_months = sorted(set(purchase_dict.keys()).union(sales_dict.keys()))
    combined_report = []

    for month in all_months:
        combined_report.append({
            'month': 'Unknown' if not month else month.strftime('%B'),
            'total_purchase_quantity': purchase_dict.get(month, {}).get('total_purchase_quantity', 0),
            'total_purchase': purchase_dict.get(month, {}).get('total_purchase', 0),
            'total_sale_quantity': sales_dict.get(month, {}).get('total_sale_quantity', 0),
            'total_sale': sales_dict.get(month, {}).get('total_sale', 0),
        })
    return combined_report


def report_sale(request):
    date = timezone.now().today()
    doc_order = models.DocOrder.objects

    sale_year = doc_order.filter(added_at__year=date.year).aggregate(sale_sum_y=Sum("total_sum"))["sale_sum_y"]
    sale_month = doc_order.filter(
        added_at__year=date.year, added_at__month=date.month).aggregate(sale_sum_m=Sum("total_sum"))["sale_sum_m"]
    sale_quarter = get_quarter_data(doc_order, "total_sum", date)

    doc_order_item = models.DocOrderItem.objects
    sale_quantity_year = doc_order_item.filter(
        doc_order__added_at__year=date.year).aggregate(total_y=Sum("quantity"))["total_y"]
    sale_quantity_month = doc_order_item.filter(
        doc_order__added_at__year=date.year,
        doc_order__added_at__month=date.month).aggregate(total_m=Sum("quantity"))["total_m"]
    sale_quantity_quarter = get_quarter_data(doc_order_item, "quantity", date)

    def display_amount(value):
        if getattr(settings, "ERP_DEMO", False):
            return number_format(value or 0, decimal_pos=2, force_grouping=True)
        return f"{value:,.2f}" if value else 0.00

    total_report = {
        "sale_year": display_amount(sale_year),
        "sale_month": display_amount(sale_month),
        "sale_quarter": display_amount(sale_quarter),
        "sale_quantity_year": display_amount(sale_quantity_year),
        "sale_quantity_month": display_amount(sale_quantity_month),
        "sale_quantity_quarter": display_amount(sale_quantity_quarter),
    }

    customers = core_models.Customer.objects.annotate(
        total_sale_sum=Sum("doc_orders__total_sum",
                           filter=Q(doc_orders__added_at__year=date.year)),
        total_paid_sum=Sum("doc_orders__paid_amount",
                           filter=Q(doc_orders__added_at__year=date.year)),
        total_debt_sum=F("total_sale_sum") - F("total_paid_sum"),
        total_debt_percent=(F("total_debt_sum") * 100) / NullIf(
            F("total_sale_sum"), Value(0), output_field=DecimalField())
    ).order_by("id")

    customer_report = {
        "customers": customers,
    }

    # one grouped query per source instead of three aggregates per category (N+1 on the report page)
    year_purchases = {
        row["category"]: row
        for row in models.DocPurchaseItem.objects.filter(added_at__year=date.year, category__isnull=False)
        .values("category")
        .annotate(total_quantity=Sum("quantity"), total_cost=Sum(F("quantity") * F("purchase_price")))
    }
    year_sales = {
        row["category"]: row
        for row in models.DocOrderItem.objects.filter(added_at__year=date.year, category__isnull=False)
        .values("category")
        .annotate(total_quantity=Sum("quantity"), total_revenue=Sum(F("quantity") * F("sale_price")))
    }
    year_warehouse = {
        row["category"]: row
        for row in models.Warehouse.objects.filter(added_at__year=date.year, category__isnull=False)
        .values("category")
        .annotate(total_quantity=Sum("quantity"), total_price=Sum(F("quantity") * F("sell_price")))
    }
    result = []

    for category in core_models.ProductCategory.objects.all():
        purchase_data = year_purchases.get(category.id, {})
        total_purchase_count = purchase_data.get("total_quantity") or 0
        purchase_total = purchase_data.get("total_cost") or 0

        sold_data = year_sales.get(category.id, {})
        total_sold_count = sold_data.get("total_quantity") or 0
        sold_total = sold_data.get("total_revenue") or 0

        in_warehouse = year_warehouse.get(category.id, {})
        in_warehouse_count = in_warehouse.get("total_quantity") or 0
        in_warehouse_total = in_warehouse.get("total_price") or 0

        sold_percent = ((total_sold_count * 100) / total_purchase_count) if total_purchase_count else 0

        result.append({
            'name': category.name,
            'total_purchase_count': display_amount(total_purchase_count) if total_purchase_count else 0,
            'total_sold_count': display_amount(total_sold_count) if total_sold_count else 0,
            'in_warehouse_count': display_amount(in_warehouse_count) if in_warehouse_count else 0,
            'in_warehouse_price': display_amount(in_warehouse_total) if in_warehouse_total else 0,
            'sold_percent': sold_percent,
            'purchase_total': display_amount(purchase_total),
            'sold_total': display_amount(sold_total),
        })

    category_report = {
        "year": date.year,
        "category": result,
        "month_report": get_month_report(date)
    }

    context = total_report | customer_report | category_report
    return render(request, "pages/reports/sales.html", context=context)
