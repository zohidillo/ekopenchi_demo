from django.utils.translation import gettext
from django import forms

import src.core.models as models
import src.documents.models as document_models
from src.apps.core.forms.base import UzbekErrorsMixin


class OrganizationPaymentHistoryForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.OrganizationPaymentHistory
        fields = ("id", "doc_purchase", "amount")

        widgets = {
            "id": forms.HiddenInput(),
            "doc_purchase": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "amount": forms.NumberInput(attrs={"class": "input input-bordered w-full"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doc_purchase"].queryset = document_models.DocPurchase.objects.select_related("organization_debt")
        self.fields["doc_purchase"].required = True
        self.fields["doc_purchase"].error_messages["required"] = gettext("To'lov qaysi xarid uchun ekanini tanlang.")
        if self.instance.pk:
            self.fields["doc_purchase"].disabled = True

    def clean_doc_purchase(self):
        doc_purchase = self.cleaned_data.get("doc_purchase")
        if doc_purchase is not None and not hasattr(doc_purchase, "organization_debt"):
            raise forms.ValidationError(gettext("Bu xarid bo'yicha qarz topilmadi."))
        return doc_purchase
