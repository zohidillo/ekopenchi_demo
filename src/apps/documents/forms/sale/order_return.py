from django import forms

import src.documents.models as models
from src.apps.documents.forms.sale.order import UniqueProductFormSet
from src.apps.core.forms.base import UzbekErrorsMixin


class DocOrderReturnForm(UzbekErrorsMixin, forms.ModelForm):
    waybill_number = forms.CharField(max_length=12, required=True)

    class Meta:
        model = models.DocOrderReturn
        fields = ("doc_order", "reason", "status")
        widgets = {
            "doc_order": forms.Select(attrs={"class": "select select-bordered w-full"}),  # waybill_number ga class berish
            "status": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "reason": forms.TextInput(attrs={"class": "input input-bordered w-full"}),
        }

    def __init__(self, *args, **kwargs):
        super(DocOrderReturnForm, self).__init__(*args, **kwargs)
        self.fields["doc_order"].queryset = models.DocOrder.objects.select_related("customer")


class DocOrderReturnItemForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.DocOrderReturnItem
        fields = ("product", "quantity")
        labels = {"product": "Mahsulot", "quantity": "Miqdor"}
        widgets = {
            "id": forms.HiddenInput(),
            "product": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "quantity": forms.NumberInput(attrs={"class": "input input-bordered w-full"}),
        }

    def __init__(self, *args, **kwargs):
        super(DocOrderReturnItemForm, self).__init__(*args, **kwargs)
        self.fields["product"].queryset = models.Warehouse.objects.select_related("product")

