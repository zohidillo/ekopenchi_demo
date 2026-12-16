from django.utils.translation import gettext
from django.contrib import messages
from django.views.generic import ListView
from django_filters.views import FilterView
from django.shortcuts import render, redirect, get_object_or_404

from django.db import transaction

import src.core.models as models
import src.apps.core.forms as forms
import src.apps.core.filters as filters
import src.documents.models as document_models
from src.apps.core.forms.base import FORM_ERROR_SUMMARY
from src.services.record_payment import PurchaseDebtMissing, record_organization_payment


class OrganizationPaymentsListView(FilterView, ListView):
    model = models.OrganizationPaymentHistory
    queryset = models.OrganizationPaymentHistory.objects.select_related("doc_purchase")
    paginate_by = 15
    filterset_class = filters.OrganizationPaymentFilter
    template_name = "pages/payments/organization/list.html"


def get_locked_purchase_debt(doc_purchase_id):
    return models.OrganizationDebt.objects.select_for_update().filter(doc_purchase_id=doc_purchase_id).first()


def create_organization_payment_history(request):
    if request.method == 'POST':
        form = forms.OrganizationPaymentHistoryForm(request.POST)
        if form.is_valid():
            try:
                record_organization_payment(form.save(commit=False), request.user)
            except PurchaseDebtMissing as error:
                messages.error(request, error.messages[0])
                return redirect("/payments/organization/create")
            messages.success(request, gettext("To'lov qo'shildi"))
            return redirect("/payments/organization/list")
        else:
            messages.error(request, FORM_ERROR_SUMMARY)
    else:
        form = forms.OrganizationPaymentHistoryForm()
    return render(request, "pages/payments/organization/form.html", {"form": form})


def update_organization_payment_history(request, pk):
    old_payment = get_object_or_404(models.OrganizationPaymentHistory.objects.select_related("doc_purchase"), pk=pk)
    if old_payment.source != models.CONSTANTS.ORGANIZATION_PAYMENT_SOURCE.manual:
        messages.error(request, gettext("Bu yozuv avtomatik yaratilgan va tahrirlanmaydi. "
                                "Tuzatish uchun xarid qaytarish hujjati yoki yangi to'lovdan foydalaning."))
        return redirect("/payments/organization/list")
    old_amount = old_payment.amount

    if request.method == 'POST':
        form = forms.OrganizationPaymentHistoryForm(request.POST, instance=old_payment)
        if form.is_valid():
            with transaction.atomic():
                payment = form.save(commit=False)
                payment.modified_by = request.user
                payment.payment_type = models.CONSTANTS.PAYMENT_TYPE.payment

                amount_difference = payment.amount - old_amount

                debt = get_locked_purchase_debt(payment.doc_purchase_id)
                if debt is None:
                    transaction.set_rollback(True)
                    messages.error(request, gettext("Bu xarid bo'yicha qarz topilmadi."))
                    return redirect("/payments/organization/list")

                doc = document_models.DocPurchase.objects.select_for_update().get(pk=payment.doc_purchase_id)
                doc.paid_amount += amount_difference
                doc.save()

                debt.debt_amount -= amount_difference
                debt.save()

                payment.save()
                messages.success(request, gettext("To'lov yangilandi"))
                return redirect("/payments/organization/list")
        else:
            messages.error(request, FORM_ERROR_SUMMARY)
    else:
        form = forms.OrganizationPaymentHistoryForm(instance=old_payment)
    return render(request, "pages/payments/organization/form.html", {"form": form, "payment": old_payment})
