from django.utils.translation import gettext
from decimal import Decimal

from django import forms

import src.core.models as models
import src.documents.models as document_models
from src.apps.core.forms.base import UzbekErrorsMixin


def over_limit_message(limit):
    return gettext("Summa qoldiq qarzdan (%(limit)s) oshmasligi kerak.") % {"limit": limit}


def payment_limit(customer, doc_order, old_debt, old_amount=Decimal("0"), lock=False):
    """Largest amount a customer payment may have: the remaining debt of the order, or the customer's total debt
    for an "old debt" payment. On edit the old amount is already inside the debt, so it is added back.
    With lock=True the DocOrder / CustomerDebt row is read with select_for_update() (call inside transaction.atomic)."""
    limit = Decimal("0")
    if doc_order is not None:
        orders = document_models.DocOrder.objects.filter(pk=doc_order.pk)
        if lock:
            orders = orders.select_for_update()
        order = orders.first()
        if order is not None:
            limit = Decimal(order.total_sum or 0) - Decimal(order.paid_amount or 0)
    elif old_debt and customer is not None:
        debts = models.CustomerDebt.objects.filter(customer=customer).order_by("id")
        if lock:
            debts = debts.select_for_update()
        debt = debts.first()
        if debt is not None:
            limit = Decimal(debt.total_debt or 0)
    return limit + Decimal(old_amount or 0)


class CustomerPaymentHistoryForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.PaymentHistory
        fields = ("id", "customer", "doc_order", "amount", "old_debt")

        widgets = {
            "id": forms.HiddenInput(),
            "customer": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "doc_order": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "amount": forms.NumberInput(attrs={"class": "input input-bordered w-full"}),
            "old_debt": forms.CheckboxInput(attrs={"class": "checkbox mx-2"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doc_order"].queryset = document_models.DocOrder.objects.filter(
            is_completed=True).select_related("customer")
        self.fields["doc_order"].error_messages["invalid_choice"] = (
            gettext("Yakunlanmagan buyurtmaga to'lov qabul qilinmaydi (buyurtma topilmadi yoki hali yakunlanmagan)."))
        self.fields["customer"].error_messages["required"] = gettext("Haridorni tanlang.")
        self.fields["amount"].error_messages["required"] = gettext("Summa 0 dan katta bo'lishi kerak.")
        if self.instance.pk:
            for name in ("customer", "doc_order", "old_debt"):
                self.fields[name].disabled = True

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")
        customer = cleaned_data.get("customer")
        doc_order = cleaned_data.get("doc_order")
        old_debt = cleaned_data.get("old_debt")

        if "amount" in cleaned_data and (amount is None or amount <= 0):
            self.add_error("amount", gettext("Summa 0 dan katta bo'lishi kerak."))
        if "doc_order" in cleaned_data and not old_debt and doc_order is None:
            raise forms.ValidationError(
                gettext("To'lov qaysi buyurtma uchun ekanini tanlang yoki \"Eski qarz\"ni belgilang."))
        if old_debt and doc_order is not None:
            raise forms.ValidationError(gettext("Bir to'lovda ham buyurtma, ham eski qarz tanlab bo'lmaydi."))
        if doc_order is not None:
            if customer is not None and doc_order.customer_id != customer.pk:
                self.add_error("doc_order", gettext("Bu buyurtma tanlangan haridorga tegishli emas."))
            if not doc_order.is_completed:
                self.add_error("doc_order", gettext("Yakunlanmagan buyurtmaga to'lov qabul qilinmaydi."))
        if self.errors:
            return cleaned_data

        # on edit self.instance still holds the saved amount: _post_clean() runs after clean()
        old_amount = self.instance.amount if self.instance.pk else Decimal("0")
        limit = payment_limit(customer, doc_order, old_debt, old_amount=old_amount)
        if amount > limit:
            self.add_error("amount", over_limit_message(limit))
        return cleaned_data
