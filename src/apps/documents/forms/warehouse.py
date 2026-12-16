from django import forms

import src.documents.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class WarehouseForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.Warehouse
        fields = ["product", "quantity", "sell_price"]
        widgets = {
            "product": forms.Select(attrs={"class": "select select-bordered w-full", "disabled": "disabled"}),
            "quantity": forms.TextInput(attrs={"class": "input input-bordered w-full", "disabled": "disabled"}),
            "sell_price": forms.TextInput(attrs={"class": "input input-bordered w-full"}),
        }
