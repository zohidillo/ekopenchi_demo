import os
import tempfile
from weasyprint import HTML
from django.conf import settings
from django.templatetags.static import static
from django.template.loader import get_template
from django.utils.translation import get_language
from xhtml2pdf.tags import pisaTag


def waybill_template_name():
    return "docs/demo_waybill.html" if getattr(settings, "ERP_DEMO", False) else "docs/waybill.html"


def waybill_filename(order):
    if getattr(settings, "ERP_DEMO", False):
        language = "uz" if get_language() == "uz" else "ru"
        return f"waybill-{order.pk}-{language}.pdf"
    return f"waybill_{order.waybill_number or order.pk}.pdf"


def generate_pdf(order, request=None):
    template = get_template(waybill_template_name())
    order_items = order.items.select_related('product__product__category')

    category_totals = {}
    for item in order_items:
        category_name = item.product.product.category.name
        sale_sum = item.sale_sum
        if not category_totals.get(category_name):
            category_totals[category_name] = sale_sum
        else:
            category_totals[category_name] += sale_sum
    # the waybill template does not print the logo today; kept for templates that do
    logo_url = ""
    if not getattr(settings, "ERP_DEMO", False):
        logo_url = static("images/logo.jpg")
        if request is not None:
            logo_url = request.build_absolute_uri(logo_url)
    first_debt = order.customer.debts.all().first() if order.customer else None

    context = {
        'order': order,
        "logo_url": logo_url,
        'customer': order.customer,
        "category_totals": category_totals,
        'total_sum': f"{order.total_sum:,.2f}" if order.total_sum else 0,
        'paid_amount': f"{order.paid_amount:,.2f}" if order.paid_amount else 0,
        'order_items': order.items.select_related('product__product__measurement').order_by('category', 'pk'),
        'remaining_debt': f"{order.remaining_balance:,.2f}" if order.remaining_balance else 0,
        # a customer who never owed anything has no CustomerDebt row: 0, not a server error
        "total_debt": f"{first_debt.total_debt if first_debt else 0:,.2f}",
    }

    html = template.render(context)
    directory = os.path.join(settings.MEDIA_ROOT, 'docs')
    pdf_file_name = waybill_filename(order)
    pdf_file_path = os.path.join(directory, pdf_file_name)
    os.makedirs(directory, exist_ok=True)

    # a temporary name and os.replace(): a reader (or a second build of the same order) never sees half a file
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=f".{pdf_file_name}.", suffix=".tmp")
    os.close(fd)
    try:
        HTML(string=html).write_pdf(tmp_path)
        os.replace(tmp_path, pdf_file_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    relative_pdf_path = os.path.join('docs', pdf_file_name)
    full_url = os.path.join(settings.MEDIA_URL, relative_pdf_path)

    return full_url
