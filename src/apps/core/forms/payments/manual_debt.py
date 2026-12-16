from django.utils.translation import gettext
from decimal import Decimal

from django import forms
from django.utils import timezone

import src.core.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class CustomerManualDebtForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.CustomerManualDebt
        fields = ("customer", "amount", "debt_date", "note")
        widgets = {
            "customer": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "amount": forms.NumberInput(attrs={"class": "input input-bordered w-full", "min": "0.01", "step": "0.01"}),
            "debt_date": forms.DateInput(attrs={"type": "date", "class": "input input-bordered w-full"}, format="%Y-%m-%d"),
            "note": forms.TextInput(attrs={"class": "input input-bordered w-full", "maxlength": "500"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = models.Customer.objects.order_by("first_name")
        self.fields["customer"].empty_label = gettext("Haridorni tanlang")
        self.fields["customer"].error_messages["required"] = gettext("Haridorni tanlang.")
        self.fields["customer"].error_messages["invalid_choice"] = gettext("Bunday haridor topilmadi.")
        self.fields["amount"].error_messages["required"] = gettext("Summa 0 dan katta bo'lishi kerak.")
        self.fields["amount"].error_messages["invalid"] = gettext("Summani raqam bilan yozing.")
        self.fields["debt_date"].error_messages["required"] = gettext("Sana majburiy.")
        self.fields["debt_date"].error_messages["invalid"] = gettext("Sana noto'g'ri formatda.")
        self.fields["note"].error_messages["required"] = gettext("Izoh majburiy: nima olingani va qayerdan ekanini yozing.")
        self.fields["debt_date"].initial = timezone.localdate()

    def clean_debt_date(self):
        debt_date = self.cleaned_data.get("debt_date")
        if debt_date is None:
            raise forms.ValidationError(gettext("Sana majburiy."))
        if debt_date > timezone.localdate():
            raise forms.ValidationError(gettext("Sana kelajakda bo'lishi mumkin emas."))
        return debt_date

    def clean_amount(self):
        amount = self.cleaned_data.get("amount")
        if amount is None or amount <= 0:
            raise forms.ValidationError(gettext("Summa 0 dan katta bo'lishi kerak."))
        return amount

    def clean_note(self):
        note = (self.cleaned_data.get("note") or "").strip()
        if not note:
            raise forms.ValidationError(gettext("Izoh majburiy: nima olingani va qayerdan ekanini yozing."))
        return note

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")
        # on edit self.instance still holds the saved amount: _post_clean() runs after clean()
        if self.instance.pk and amount is not None and amount < self.instance.amount:
            debt = models.CustomerDebt.objects.filter(customer_id=self.instance.customer_id).order_by("id").first()
            total_debt = Decimal(debt.total_debt or 0) if debt else Decimal("0")
            if total_debt + amount - self.instance.amount < 0:
                self.add_error(
                    "amount",
                    gettext("Qarzni bunchalik kamaytirib bo'lmaydi: haridor bu qarzning bir qismini allaqachon to'lagan."))
        return cleaned_data
