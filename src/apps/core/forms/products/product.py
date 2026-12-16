from django.utils.translation import gettext_lazy
from django import forms
import src.core.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class ProductForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.Product
        fields = ['name', 'category', 'measurement']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input input-bordered w-full', 'placeholder': gettext_lazy('Product Name')}),
            'category': forms.Select(attrs={'class': 'select select-bordered w-full'}),
            'measurement': forms.Select(attrs={'class': 'select select-bordered w-full'}),
        }

