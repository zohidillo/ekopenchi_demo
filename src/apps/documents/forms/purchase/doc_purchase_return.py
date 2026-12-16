from django.utils.translation import gettext
from django import forms

import src.core.models as core_models
import src.documents.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class DocPurchaseReturnForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.DocPurchaseReturn
        fields = ("reason", "doc_purchase", "status")

        widgets = {
            "reason": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "status": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "doc_purchase": forms.Select(attrs={"class": "select select-bordered w-full"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # without a purchase the return cannot be counted (it used to end in a server error)
        self.fields["doc_purchase"].required = True
        self.fields["doc_purchase"].error_messages["required"] = gettext("Qaysi sotib olishdan qaytarilishini tanlang.")


class DocPurchaseReturnItemsForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.DocPurchaseReturnItem
        fields = ("product", "quantity")

        widgets = {
            "id": forms.HiddenInput(),
            "product": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "quantity": forms.NumberInput(attrs={"class": "input input-bordered w-full"})
        }

    def __init__(self, *args, **kwargs):
        super(DocPurchaseReturnItemsForm, self).__init__(*args, **kwargs)
        self.fields["product"].queryset = core_models.Product.objects.select_related("category", "measurement")
