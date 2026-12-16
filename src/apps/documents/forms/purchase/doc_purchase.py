from django import forms
import src.core.models as core_models
import src.documents.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class DocPurchaseForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.DocPurchase
        fields = ('supplier', "paid_amount", "status")
        widgets = {
            'id': forms.HiddenInput(),
            'status': forms.Select(attrs={'class': 'select select-bordered w-full'}),
            'supplier': forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
            'paid_amount': forms.NumberInput(attrs={'class': 'input input-bordered w-full'}),
        }


class DocPurchaseItemForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.DocPurchaseItem
        fields = ('product', 'quantity', 'purchase_price')
        labels = {'product': "Mahsulot", 'quantity': "Miqdor", 'purchase_price': "Sotib olish narxi"}
        widgets = {
            'id': forms.HiddenInput(),
            'product': forms.Select(attrs={'class': 'select select-bordered w-full'}),
            'quantity': forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
            'purchase_price': forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
        }

    def __init__(self, *args, **kwargs):
        super(DocPurchaseItemForm, self).__init__(*args, **kwargs)
        self.fields["product"].queryset = core_models.Product.objects.select_related("category", "measurement")
