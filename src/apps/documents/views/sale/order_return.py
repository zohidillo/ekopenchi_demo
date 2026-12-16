from django.utils.translation import gettext
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.generic.list import ListView
from django.forms.models import modelformset_factory

from decimal import Decimal
from src.apps.documents.forms.sale.order_return import *
import src.core.models as core_models
from src.services.order_return import complete_order_return, recalculate_order_return


class ReturnOrderListView(ListView):
    model = models.DocOrderReturn
    queryset = models.DocOrderReturn.objects.select_related("created_by", "doc_order__customer")
    paginate_by = 15
    template_name = "pages/documents/order-return/list.html"


FORM_ERROR_MESSAGE = "Qaytarishni saqlab bo'lmadi: belgilangan maydonlarni tuzating."
ORDER_NOT_FOUND_MESSAGE = "Bu raqamli buyurtma topilmadi."
RETURN_COMPLETED = core_models.CONSTANTS.DOC_ORDER_RETURN_STATUS.completed


def invalid_return_message(order_form, formset):
    # one short toast; every message is shown under its own field / line
    return gettext(FORM_ERROR_MESSAGE)


def attach_return_error(error, order_form, formset):
    """Puts a fix_amounts() error under the quantity of its line when the error names one."""
    text = " ".join(error.messages)
    warehouse_id = getattr(error, "warehouse_id", None)
    if warehouse_id is not None:
        for form in formset.forms:
            cleaned = getattr(form, "cleaned_data", None) or {}
            product = cleaned.get("product")
            if product is not None and product.pk == warehouse_id and not cleaned.get("DELETE"):
                form.add_error("quantity", text)
                return
    order_form.add_error(None, text)


@transaction.atomic
def create_order_return(request):
    # Create a formset for DocOrderReturnItem
    doc_order_return_item_formset = modelformset_factory(models.DocOrderReturnItem, form=DocOrderReturnItemForm,
                                                         formset=UniqueProductFormSet, can_delete=True, extra=0)

    if request.method == 'POST':
        order_form = DocOrderReturnForm(request.POST)
        formset = doc_order_return_item_formset(request.POST, queryset=models.DocOrderReturnItem.objects.none())

        if order_form.is_valid() and formset.is_valid():
            waybill_number = order_form.cleaned_data.pop("waybill_number")

            # Retrieve the related DocOrder by waybill_number
            first_doc = models.DocOrder.objects.filter(waybill_number=waybill_number).first()
            if first_doc is not None:
                error = None
                # a savepoint: on an error the writes are undone and the same bound form is shown again
                with transaction.atomic():
                    # Save the DocOrderReturn instance
                    doc_order_return = order_form.save(commit=False)
                    doc_order_return.created_by = request.user
                    doc_order_return.doc_order = first_doc
                    doc_order_return.save()
                    for form in formset:
                        if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                            item = form.save(commit=False)
                            item.return_order = doc_order_return
                            item.created_by = request.user
                            try:
                                item.save()
                            except ValidationError as e:
                                error = f"Qaytarishni saqlab bo'lmadi: {' '.join(e.messages)}"
                                form.add_error("product", " ".join(e.messages))
                                break

                    if error is None:
                        if doc_order_return.status == RETURN_COMPLETED:
                            # "Qaytarishni yakunlash" on the create page: one step, the same service as the update page
                            try:
                                doc_order_return = complete_order_return(doc_order_return, request.user)
                            except ValidationError as e:
                                error = f"Qaytarishni yakunlab bo'lmadi: {' '.join(e.messages)}"
                                attach_return_error(e, order_form, formset)
                        else:
                            recalculate_order_return(doc_order_return)
                            doc_order_return.save()
                    if error:
                        transaction.set_rollback(True)

                if error is None:
                    if doc_order_return.returned:
                        messages.success(request, gettext("Qaytarish yakunlandi"))
                    else:
                        messages.success(request, gettext("Qoralama saqlandi"))
                    return redirect(f"/document/sales-return/update/{doc_order_return.id}")
                messages.error(request, error)
            else:
                order_form.add_error("waybill_number", gettext(ORDER_NOT_FOUND_MESSAGE))
                messages.error(request, gettext(ORDER_NOT_FOUND_MESSAGE))
        else:
            messages.error(request, invalid_return_message(order_form, formset))
    else:
        # If GET, create an empty form and formset
        order_form = DocOrderReturnForm()
        formset = doc_order_return_item_formset(queryset=models.DocOrderReturnItem.objects.none())

    return render(request, 'pages/documents/order-return/form.html', {
        "return_order_form": order_form,
        "formset": formset,
        "status": "update"
    })


@transaction.atomic
def update_order_return(request, pk):
    queryset = models.DocOrderReturn.objects.select_related("doc_order__customer")
    if request.method == 'POST':
        queryset = queryset.select_for_update(of=("self",))
    return_order = get_object_or_404(queryset, id=pk)

    if request.method == 'POST' and return_order.returned:
        messages.error(request, gettext("Yakunlangan qaytarish hujjatini tahrirlab bo'lmaydi."))
        return redirect(f'/document/sales-return/update/{return_order.id}')

    return_order_item_formset = modelformset_factory(
        models.DocOrderReturnItem,
        form=DocOrderReturnItemForm,
        formset=UniqueProductFormSet,
        extra=0,
        can_delete=True,
    )

    if request.method == 'POST':
        return_order_form = DocOrderReturnForm(request.POST, instance=return_order)
        formset = return_order_item_formset(
            request.POST,
            queryset=models.DocOrderReturnItem.objects.filter(return_order=return_order)
        )
        total_formset = formset.total_form_count()

        if return_order_form.is_valid() and formset.is_valid():
            return_order_form.cleaned_data.pop("waybill_number")
            error = None
            with transaction.atomic():
                doc_return = return_order_form.save(commit=False)
                doc_return.modified_by = request.user
                doc_return.save()

                for form in formset.deleted_forms:
                    if form.instance.pk:
                        form.instance.delete()

                try:
                    with transaction.atomic():
                        for form in formset:
                            if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                                product = form.cleaned_data.get("product")
                                if product:
                                    return_item = form.save(commit=False)
                                    return_item.return_order = return_order
                                    return_item.modified_by = request.user
                                    try:
                                        return_item.save()
                                    except ValidationError as e:
                                        form.add_error("product", " ".join(e.messages))
                                        raise
                except ValidationError as e:
                    error = f"Qaytarishni saqlab bo'lmadi: {' '.join(e.messages)}"
                except IntegrityError:
                    error = UniqueProductFormSet.duplicate_message
                    return_order_form.add_error(None, error)

                if error is None:
                    if doc_return.status == RETURN_COMPLETED:
                        try:
                            doc_return = complete_order_return(doc_return, request.user)
                        except ValidationError as e:
                            error = f"Qaytarishni yakunlab bo'lmadi: {' '.join(e.messages)}"
                            attach_return_error(e, return_order_form, formset)
                    else:
                        recalculate_order_return(doc_return)
                        doc_return.save()
                if error:
                    transaction.set_rollback(True)

            if error is None:
                messages.success(request, gettext("Ma'lumotlar saqlandi"))
                return redirect(f'/document/sales-return/update/{doc_return.id}')
            messages.error(request, error)
        else:
            messages.error(request, invalid_return_message(return_order_form, formset))
        # the page shows the saved document; the bound form keeps what was typed
        return_order = models.DocOrderReturn.objects.select_related("doc_order__customer").get(pk=pk)

    else:
        return_order_form = DocOrderReturnForm(instance=return_order)
        formset = return_order_item_formset(
            queryset=models.DocOrderReturnItem.objects.filter(return_order=return_order)
        )
        total_formset = formset.total_form_count()

    context = {
        'return_order_form': return_order_form,
        'formset': formset,
        'return_order': return_order,
        "status": "update", "total_formset": total_formset,
        "total_debt": return_order.doc_order.customer.get_total_debt
    }

    return render(request, 'pages/documents/order-return/form.html', context)
