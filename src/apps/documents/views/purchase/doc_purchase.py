from django.utils.translation import gettext
from django.db import transaction
from django.contrib import messages
from django.views.generic import ListView
from django_filters.views import FilterView
from django.forms import modelformset_factory
from django.shortcuts import render, redirect, get_object_or_404

from decimal import Decimal
import src.documents.models as models
import src.apps.documents.filters as filters
from src.apps.documents.forms.purchase.doc_purchase import DocPurchaseForm, DocPurchaseItemForm
from src.apps.core.views.mixins import SortableListMixin, money_difference

OVERPAYMENT_MESSAGE = "To'langan summa xarid summasidan oshmasligi kerak."


class DocPurchaseListView(SortableListMixin, FilterView, ListView):
    ORDERING_FIELDS = {
        "id": "id",
        "supplier": "supplier",
        "total_purchase_sum": "total_purchase_sum",
        "debt": money_difference("total_purchase_sum", "paid_amount"),
        "added_at": "added_at",
    }
    model = models.DocPurchase
    queryset = models.DocPurchase.objects.select_related("created_by")
    paginate_by = 15
    filterset_class = filters.DocumentPurchaseFilter
    template_name = "pages/documents/purchase/list.html"


FORM_ERROR_MESSAGE = "Xaridni saqlab bo'lmadi: belgilangan maydonlarni tuzating."


def invalid_purchase_message(doc_purchase_form, formset):
    # one short toast; every message is shown under its own field / line
    return gettext(FORM_ERROR_MESSAGE)


@transaction.atomic
def create_doc_purchase(request):
    doc_purchase_item_form_set = modelformset_factory(models.DocPurchaseItem, form=DocPurchaseItemForm, extra=0,
                                                      can_delete=True)

    if request.method == 'POST':
        doc_purchase_form = DocPurchaseForm(request.POST)
        formset = doc_purchase_item_form_set(request.POST, queryset=models.DocPurchaseItem.objects.none())
        if doc_purchase_form.is_valid() and formset.is_valid():
            error = None
            # a savepoint: on an error the writes are undone and the same bound form is shown again
            with transaction.atomic():
                doc_purchase = doc_purchase_form.save(commit=False)
                doc_purchase.created_by = request.user
                # always inserted as pending: a new row skips calculation(), so "completed" here would never
                # reach the warehouse. Completion runs below, after the lines exist (as on the update page).
                completing = doc_purchase.status == "completed"
                doc_purchase.status = "pending"
                doc_purchase.save()

                for form in formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        product_id = form.cleaned_data.get('product')
                        quantity = form.cleaned_data.get('quantity')
                        purchase_price = form.cleaned_data.get('purchase_price')
                        if product_id:
                            doc_purchase_item = form.save(commit=False)
                            doc_purchase_item.doc_purchase = doc_purchase
                            doc_purchase_item.product = product_id
                            doc_purchase_item.quantity = quantity
                            doc_purchase_item.purchase_price = purchase_price
                            doc_purchase_item.created_by = doc_purchase.created_by
                            doc_purchase_item.save()

                doc_purchase.calculate_total()
                if Decimal(doc_purchase.paid_amount or 0) > Decimal(doc_purchase.total_purchase_sum or 0):
                    error = gettext(OVERPAYMENT_MESSAGE)
                    doc_purchase_form.add_error("paid_amount", error)
                    transaction.set_rollback(True)
                elif completing:
                    # DocPurchase.save() writes the lines to the warehouse and the payment/debt rows once
                    doc_purchase.status = "completed"
                    doc_purchase.save()
                else:
                    # Only this column: DocPurchase.save() runs calculation() (warehouse writes) even with update_fields
                    models.DocPurchase.objects.filter(pk=doc_purchase.pk).update(
                        total_purchase_sum=doc_purchase.total_purchase_sum)

            if error is None:
                messages.success(request, gettext("Hammasi saqlandi"))
                return redirect(f'/document/purchase/update/{doc_purchase.id}')
            messages.error(request, error)
        else:
            messages.error(request, invalid_purchase_message(doc_purchase_form, formset))
    else:
        doc_purchase_form = DocPurchaseForm()
        formset = doc_purchase_item_form_set(queryset=models.DocPurchaseItem.objects.none())

    return render(request, 'pages/documents/purchase/form.html', {
        'doc_purchase_form': doc_purchase_form,
        'formset': formset,
    })


@transaction.atomic
def update_doc_purchase(request, pk):
    total_forms = 0
    queryset = models.DocPurchase.objects.all()
    if request.method == 'POST':
        queryset = queryset.select_for_update()
    doc_purchase = get_object_or_404(queryset, pk=pk)

    if request.method == 'POST' and doc_purchase.writen_to_warehouse:
        messages.error(request, gettext("Yakunlangan xaridni tahrirlab bo'lmaydi. "
                                "O'zgartirish uchun qaytarish hujjatidan foydalaning."))
        return redirect(f'/document/purchase/update/{doc_purchase.id}')

    doc_purchase_item_form_set = modelformset_factory(models.DocPurchaseItem, form=DocPurchaseItemForm, extra=0,
                                                      can_delete=True)

    if request.method == 'POST':
        doc_purchase_form = DocPurchaseForm(request.POST, instance=doc_purchase)
        formset = doc_purchase_item_form_set(request.POST, queryset=doc_purchase.items.all())
        total_forms = formset.total_form_count()

        if doc_purchase_form.is_valid() and formset.is_valid():
            error = None
            with transaction.atomic():
                doc_purchase = doc_purchase_form.save(commit=False)
                doc_purchase.created_by = request.user

                for form in formset:
                    if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                        product_id = form.cleaned_data.get('product')
                        quantity = form.cleaned_data.get('quantity')
                        purchase_price = form.cleaned_data.get('purchase_price')
                        if product_id:
                            doc_purchase_item = form.save(commit=False)

                            doc_purchase_item.doc_purchase = doc_purchase
                            doc_purchase_item.product = product_id
                            doc_purchase_item.quantity = quantity
                            doc_purchase_item.purchase_price = purchase_price
                            doc_purchase_item.modified_by = doc_purchase.created_by
                            doc_purchase_item.save()

                for form in formset.deleted_forms:
                    if form.instance.pk:
                        form.instance.delete()

                doc_purchase.calculate_total()
                if Decimal(doc_purchase.paid_amount or 0) > Decimal(doc_purchase.total_purchase_sum or 0):
                    error = gettext(OVERPAYMENT_MESSAGE)
                    doc_purchase_form.add_error("paid_amount", error)
                    transaction.set_rollback(True)
                else:
                    # Saved after the items: DocPurchase.save() writes the items to the warehouse when completed
                    doc_purchase.save()

            if error is None:
                messages.success(request, gettext("Hammasi saqlandi"))
                return redirect(f'/document/purchase/update/{doc_purchase.id}')
            messages.error(request, error)
        else:
            messages.error(request, invalid_purchase_message(doc_purchase_form, formset))
        # the page shows the saved document; the bound form keeps what was typed
        doc_purchase = models.DocPurchase.objects.get(pk=pk)
    else:
        doc_purchase_form = DocPurchaseForm(instance=doc_purchase)
        formset = doc_purchase_item_form_set(queryset=doc_purchase.items.all())
        total_forms = formset.total_form_count()

    return render(request, 'pages/documents/purchase/form.html', {
        'doc_purchase_form': doc_purchase_form,
        'formset': formset,
        'doc_purchase': doc_purchase,
        "status": "update", "total_form_count": total_forms,
    })
