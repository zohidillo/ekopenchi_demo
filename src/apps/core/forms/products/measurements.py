from django import forms
import src.core.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class ProductMeasurementForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.ProductMeasurement
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
        }
