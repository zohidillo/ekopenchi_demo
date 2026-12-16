from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.db.models import Case, CharField, Value, When
from django.contrib import messages
from django_filters.views import FilterView
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.generic.list import ListView
from django.forms.models import modelformset_factory

from decimal import Decimal
from django.conf import settings
import src.documents.models as models
import src.apps.documents.filters as filters
from django.templatetags.static import static
from src.apps.documents.forms.sale.order import *
from src.services.doc_order_service import DocOrderService
import src.services.waybill as waybill_service  # module import: waybill -> src.apps -> this view is a cycle
from src.apps.core.views.mixins import SortableListMixin, money_difference
from src.apps.core.views.customers.customer import with_telegram_state
from src.apps.core.views.payments.customer import customer_from_query, form_for_customer
from src.services.telegram_bot.customer_notify import order_telegram_states
from src.services.telegram_bot.linking import can_manage_customer_telegram

OVERPAYMENT_MESSAGE = "To'langan summa buyurtma summasidan oshmasligi kerak."


class SaleOrderListView(SortableListMixin, FilterView, ListView):
    ORDERING_FIELDS = {
        "added_at": "added_at",
        "total_sum": "total_sum",
        "paid_amount": "paid_amount",
        "debt_amount": money_difference("total_sum", "paid_amount"),  # the "Qarz" column: what is still unpaid
        "customer__first_name": "customer__first_name",
        "waybill_number": "waybill_number",
    }
    model = models.DocOrder
    queryset = models.DocOrder.objects.select_related("customer", "created_by").prefetch_related("items")
    paginate_by = 15
    filterset_class = filters.SaleFilter
    template_name = "pages/documents/order/list.html"

    def get_queryset(self):
        # the "Telegramga yuborish" button of each row needs its customer's link state: two EXISTS, not N queries
        return with_telegram_state(super().get_queryset(), "customer_id").annotate(tg_state=Case(
            When(customer__isnull=True, then=Value("nocustomer")),
            When(tg_blocked=True, then=Value("blocked")),
            When(tg_linked=True, then=Value("linked")),
            default=Value("none"), output_field=CharField()))


FORM_ERROR_MESSAGE = "Sotuvni saqlab bo'lmadi: belgilangan maydonlarni tuzating."


def attach_order_error(error, doc_order_form, formset):
    """Puts a DocOrderService error under the field it belongs to: a line's quantity, the customer or the form."""
    text = " ".join(error.messages)
    warehouse_id = getattr(error, "warehouse_id", None)
    if warehouse_id is not None:
        for form in formset.forms:
            cleaned = getattr(form, "cleaned_data", None) or {}
            product = cleaned.get("product")
            if product is not None and product.pk == warehouse_id and not cleaned.get("DELETE"):
                form.add_error("quantity", text)
                return
    field = getattr(error, "field", None)
    doc_order_form.add_error(field if field in doc_order_form.fields else None, text)


def invalid_order_message(doc_order_form, formset):
    # one short toast; every message is shown under its own field / line
    return gettext(FORM_ERROR_MESSAGE)


@transaction.atomic
def create_order(request):
    doc_order_item_formset = modelformset_factory(
        models.DocOrderItem, form=DocOrderItemForm, formset=UniqueProductFormSet, can_delete=True, extra=0)

    if request.method == 'POST':
        doc_order_form = DocOrderForm(request.POST)
        formset = doc_order_item_formset(request.POST, queryset=models.DocOrderItem.objects.none())

        if doc_order_form.is_valid() and formset.is_valid():
            error = None
            # a savepoint: on an error the writes are undone and the same bound form is shown again
            with transaction.atomic():
                doc_order = doc_order_form.save(commit=False)
                doc_order.created_by = request.user
                doc_order.save()

                for form in formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        if not form.cleaned_data.get('product'):
                            continue
                        doc_order_item = form.save(commit=False)
                        doc_order_item.doc_order = doc_order
                        doc_order_item.created_by = request.user
                        doc_order_item.save()

                doc = models.DocOrder.objects.get(pk=doc_order.pk)
                doc.calculate_total_sum()
                doc.save()
                if Decimal(doc.paid_amount or 0) > Decimal(doc.total_sum or 0):
                    error = gettext(OVERPAYMENT_MESSAGE)
                    doc_order_form.add_error("paid_amount", error)
                elif doc.status == "completed":
                    try:
                        DocOrderService.complete_order(doc)
                        waybill_service.build_waybill_in_background(doc.pk)  # starts only after the commit
                    except ValidationError as e:
                        error = f"Buyurtmani yakunlab bo'lmadi: {' '.join(e.messages)}"
                        attach_order_error(e, doc_order_form, formset)
                if error:
                    transaction.set_rollback(True)

            if error is None:
                if doc.status == "completed":
                    messages.success(request, gettext("Sotuv yakunlandi"))
                    return redirect(f"/document/sales/update/{doc.id}")
                messages.success(request, gettext("Qoralama saqlandi"))
                return redirect(f"/document/sales/update/{doc_order.id}")
            messages.error(request, error)
        else:
            messages.error(request, invalid_order_message(doc_order_form, formset))
    else:
        # "Yangi sotuv" on the customer page: ?customer=<id> chooses the customer (unknown ids are ignored)
        customer = customer_from_query(request.GET)
        doc_order_form = form_for_customer(DocOrderForm, customer) if customer is not None else DocOrderForm()
        formset = doc_order_item_formset(queryset=models.DocOrderItem.objects.none())

    return render(request, "pages/documents/order/form.html", {
        "doc_order_form": doc_order_form,
        "formset": formset, "status": "create"
    })


@transaction.atomic
def update_order(request, pk):
    queryset = models.DocOrder.objects.select_related("customer")
    if request.method == 'POST':
        queryset = queryset.select_for_update(of=("self",))
    doc_order = get_object_or_404(queryset, pk=pk)

    if request.method == "POST" and doc_order.is_completed:
        messages.error(request, gettext("Yakunlangan buyurtmani tahrirlab bo'lmaydi. "
                                "O'zgartirish uchun qaytarish hujjatidan foydalaning."))
        return redirect(f"/document/sales/update/{doc_order.id}")

    doc_order_item_formset = modelformset_factory(
        models.DocOrderItem, form=DocOrderItemForm, formset=UniqueProductFormSet, can_delete=True, extra=0)

    if request.method == 'POST':
        doc_order_form = DocOrderForm(request.POST, instance=doc_order)
        formset = doc_order_item_formset(request.POST, queryset=models.DocOrderItem.objects.filter(doc_order=doc_order))
        total_form_count = formset.total_form_count()
        if doc_order_form.is_valid() and formset.is_valid():
            error = None
            with transaction.atomic():
                doc_order = doc_order_form.save(commit=False)
                doc_order.modified_by = request.user
                doc_order.save()

                for form in formset.deleted_forms:
                    if form.instance.pk:
                        form.instance.delete()

                try:
                    with transaction.atomic():
                        for form in formset:
                            if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                                quantity = form.cleaned_data.get('quantity')
                                product = form.cleaned_data.get('product')
                                if product:
                                    doc_order_item = form.save(commit=False)
                                    doc_order_item.doc_order = doc_order
                                    doc_order_item.quantity = quantity
                                    doc_order_item.modified_by = request.user
                                    doc_order_item.save()
                except IntegrityError:
                    error = UniqueProductFormSet.duplicate_message
                    doc_order_form.add_error(None, error)

                if error is None:
                    # Yangi umumiy summani hisoblash
                    doc = models.DocOrder.objects.get(pk=doc_order.pk)
                    doc.calculate_total_sum()
                    doc.save()
                    if Decimal(doc.paid_amount or 0) > Decimal(doc.total_sum or 0):
                        error = gettext(OVERPAYMENT_MESSAGE)
                        doc_order_form.add_error("paid_amount", error)
                    elif doc.status == "completed":
                        try:
                            DocOrderService.complete_order(doc)
                            waybill_service.build_waybill_in_background(doc.pk)  # starts only after the commit
                        except ValidationError as e:
                            error = f"Buyurtmani yakunlab bo'lmadi: {' '.join(e.messages)}"
                            attach_order_error(e, doc_order_form, formset)
                if error:
                    transaction.set_rollback(True)

            if error is None:
                if doc.status == "completed":
                    messages.success(request, gettext("Sotuv yakunlandi"))
                else:
                    messages.success(request, gettext("Ma'lumotlar saqlandi"))
                return redirect(f"/document/sales/update/{doc_order.id}")
            messages.error(request, error)
            # the page shows the saved draft; the bound form keeps what was typed
            doc_order = models.DocOrder.objects.select_related("customer").get(pk=pk)
        else:
            messages.error(request, invalid_order_message(doc_order_form, formset))
            doc_order = models.DocOrder.objects.select_related("customer").get(pk=pk)
    else:
        doc_order_form = DocOrderForm(instance=doc_order)
        formset = doc_order_item_formset(queryset=models.DocOrderItem.objects.filter(doc_order=doc_order))
        total_form_count = formset.total_form_count()

    return render(request, "pages/documents/order/form.html", {
        "doc_order_form": doc_order_form,
        "formset": formset, "total_form_count": total_form_count,
        "doc_order": doc_order, "status": "update",
        "is_locked": doc_order.is_completed,
        "tg": order_telegram_states([doc_order.pk]).get(doc_order.pk) if doc_order.is_completed else None,
        "can_link_telegram": can_manage_customer_telegram(request.user),
    })


def waybill(request, pk):
    order = get_object_or_404(models.DocOrder.objects.select_related("customer"), pk=pk)
    if getattr(settings, "ERP_DEMO", False):
        if not order.is_completed:
            from django.http import Http404
            raise Http404
        from src.services.waybill import ensure_waybill_pdf
        return redirect(ensure_waybill_pdf(order))
    order_items = order.items.select_related('product__product__category')

    category_totals = {}
    for item in order_items:
        category_name = item.product.product.category.name
        sale_sum = item.sale_sum
        if not category_totals.get(category_name):
            category_totals[category_name] = sale_sum
        else:
            category_totals[category_name] += sale_sum
    logo_url = request.build_absolute_uri(static('images/logo.jpg'))
    context = {
        'order': order,
        "logo_url": logo_url,
        "BASE_DIR": settings.BASE_DIR,
        'customer': order.customer,
        'category_totals': category_totals,
        'total_sum': f"{order.total_sum:,.2f}" if order.total_sum else 0,
        'paid_amount': f"{order.paid_amount:,.2f}" if order.paid_amount else 0,
        'order_items': order.items.all().order_by('category'),
        'remaining_debt': f"{order.remaining_balance:,.2f}" if order.remaining_balance else 0,
        "total_debt": f"{order.customer.get_total_debt if order.customer else 0:,.2f}",
    }
    return render(request, "docs/waybill.html", context)
