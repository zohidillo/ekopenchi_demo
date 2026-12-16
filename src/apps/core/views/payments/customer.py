from django.utils.translation import gettext
from django.contrib import messages
from django.views.generic import ListView
from django_filters.views import FilterView
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect, get_object_or_404

from django.db import transaction
from django.db.models import F

import src.core.models as models
import src.apps.core.forms as forms
import src.apps.core.filters as filters
import src.documents.models as document_models
from src.apps.core.forms.payments.customer import payment_limit, over_limit_message
from src.apps.core.forms.base import FORM_ERROR_SUMMARY
from src.apps.core.views.mixins import SortableListMixin, safe_next_url
from src.services.telegram_bot import customer_notify
from src.services.record_payment import get_locked_customer_debt, record_customer_payment


class CustomerPaymentsListView(SortableListMixin, FilterView, ListView):
    ORDERING_FIELDS = {
        "customer__first_name": "customer__first_name",
        "amount": "amount",
        "added_at": "added_at",
    }
    model = models.PaymentHistory
    queryset = models.PaymentHistory.objects.select_related("customer", "doc_order", "mobile_debt_payment")
    paginate_by = 20
    filterset_class = filters.PaymentFilter
    template_name = "pages/payments/customer/list.html"


def create_payment_history(request):
    next_url = safe_next_url(request)  # the customer page sends ?next=: a saved payment returns there
    if request.method == "POST":
        form = forms.CustomerPaymentHistoryForm(request.POST)
        if form.is_valid():
            try:
                record_customer_payment(form.save(commit=False), request.user)
            except ValidationError as error:
                messages.error(request, error.messages[0])
            else:
                messages.success(request, gettext("To'lov qo'shildi"))
                return redirect(next_url or "/payments/customer/list")
        else:
            messages.error(request, FORM_ERROR_SUMMARY)
    else:
        form = prefilled_payment_form(request.GET)
    return render(request, "pages/payments/customer/form.html", {"form": form, "next_url": next_url})


def customer_from_query(params):
    """The customer of ?customer=<id>; None for a missing, malformed or unknown id."""
    customer_id = params.get("customer", "")
    return models.Customer.objects.filter(pk=customer_id).first() if customer_id.isdigit() else None


def form_for_customer(form_class, customer, **initial):
    """An unbound form with the customer chosen. The customer combobox of the form templates reads the name and the
    debt from form.instance.customer, as after a failed POST."""
    form = form_class(initial={"customer": customer.pk, **initial})
    form.instance.customer = customer
    return form


def prefilled_payment_form(params):
    """An empty payment form, prefilled from ?customer=<id>&order=<id> (links on the receipt, customer and report pages).
    Unknown ids, an order of another customer or an order without debt are ignored: the operator gets the plain form."""
    form = forms.CustomerPaymentHistoryForm()
    order_id = params.get("order", "")
    customer = customer_from_query(params)
    order = None
    if order_id.isdigit():
        order = document_models.DocOrder.objects.filter(
            pk=order_id, is_completed=True, paid_amount__lt=F("total_sum")).first()
        if order is not None and customer is None:
            customer = order.customer
        if order is not None and (customer is None or order.customer_id != customer.pk):
            order = None
    if customer is None:
        return form
    initial = {"doc_order": order.pk} if order is not None else {}
    return form_for_customer(forms.CustomerPaymentHistoryForm, customer, **initial)


@transaction.atomic
def update_payment_history(request, pk):
    old_payment = get_object_or_404(
        models.PaymentHistory.objects.select_for_update(of=("self",)).select_related(
            "customer", "doc_order", "mobile_debt_payment"), pk=pk)
    if not old_payment.can_edit_in_crm:
        messages.error(request, gettext("Bu yozuv avtomatik yaratilgan va tahrirlanmaydi. "
                                "Tuzatish uchun qaytarish hujjati yoki yangi to'lovdan foydalaning."))
        return redirect("/payments/customer/list")
    old_amount = old_payment.amount  # Store the old amount for comparison

    if request.method == "POST":
        form = forms.CustomerPaymentHistoryForm(request.POST, instance=old_payment)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.modified_by = request.user

            # re-check under row locks (the old amount is already inside the debt, so it is allowed again)
            limit = payment_limit(payment.customer, payment.doc_order, payment.old_debt,
                                  old_amount=old_amount, lock=True)
            if payment.amount > limit:
                transaction.set_rollback(True)
                messages.error(request, over_limit_message(limit))
                return render(request, "pages/payments/customer/form.html", {"form": form, "payment": old_payment})

            # Calculate the amount difference
            amount_difference = payment.amount - old_amount
            if payment.payment_type == models.CONSTANTS.PAYMENT_TYPE.debt:
                # a "debt" row grows the debt, so its change has the opposite effect of a payment
                amount_difference = -amount_difference

            if payment.old_debt:
                debt = get_locked_customer_debt(payment.customer)
                if debt:
                    debt.total_debt -= amount_difference  # Adjust total debt based on difference
                    debt.save()
            elif payment.doc_order:
                doc = document_models.DocOrder.objects.select_for_update().get(pk=payment.doc_order.id)
                doc.paid_amount += amount_difference  # Adjust paid amount based on difference
                doc.save()

                debt = get_locked_customer_debt(payment.customer)
                if debt:
                    debt.total_debt -= amount_difference  # Adjust total debt again
                    debt.save()
            else:
                raise ValidationError(
                    gettext("To'lov qaysi buyurtma uchun ekanini tanlang yoki \"Eski qarz\"ni belgilang."))

            payment.save()
            messages.success(request, gettext("To'lov yangilandi"))
            return redirect("/payments/customer/list")
        else:
            messages.error(request, FORM_ERROR_SUMMARY)
    else:
        form = forms.CustomerPaymentHistoryForm(instance=old_payment)

    return render(request, "pages/payments/customer/form.html", {"form": form, "payment": old_payment})
