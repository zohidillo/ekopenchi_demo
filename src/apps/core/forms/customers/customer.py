from django.utils.translation import gettext
from django import forms

import src.core.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class CustomerForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.Customer
        fields = ("first_name", "last_name", "address", "phone_number")

        widgets = {
            "modified_by": forms.HiddenInput(),
            "first_name": forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
            "last_name": forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
            "address": forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
            "phone_number": forms.TextInput(attrs={'class': 'input input-bordered w-full'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["first_name"].error_messages["required"] = gettext("Ismni kiriting.")
