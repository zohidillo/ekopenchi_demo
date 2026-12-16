from django import forms
from django.forms.models import BaseModelFormSet
from django.utils.translation import gettext_lazy

import src.documents.models as models
from src.apps.core.forms.base import UzbekErrorsMixin


class UniqueProductFormSet(BaseModelFormSet):
    duplicate_message = gettext_lazy("Bu mahsulot shu hujjatda allaqachon tanlangan.")

    def clean(self):
        super().clean()
        # saved rows of the document that were not posted back still occupy their product
        posted_pks = {form.instance.pk for form in self.forms if form.instance.pk}
        seen = {row.product_id for row in self.get_queryset() if row.pk not in posted_pks}
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or not form.cleaned_data:
                continue
            if self.can_delete and self._should_delete_form(form):
                continue
            product = form.cleaned_data.get("product")
            if product is None:
                continue
            if product.pk in seen:
                form.add_error("product", self.duplicate_message)
            else:
                seen.add(product.pk)


class DocOrderForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.DocOrder
        fields = ("customer", "status", "payment_method", "paid_amount", "due_date")
        widgets = {
            "customer": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "status": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "payment_method": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "paid_amount": forms.NumberInput(attrs={"class": "input input-bordered w-full"}),
            "due_date": forms.DateInput(attrs={"class": "input input-bordered w-full", "type": "date"}),
        }


class DocOrderItemForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.DocOrderItem
        fields = ("product", "quantity")
        labels = {"product": "Mahsulot", "quantity": "Miqdor"}
        widgets = {
            "id": forms.HiddenInput(),
            "product": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "quantity": forms.NumberInput(attrs={"class": "input input-bordered w-full"}),
        }

    def __init__(self, *args, **kwargs):
        super(DocOrderItemForm, self).__init__(*args, **kwargs)
        self.fields["product"].queryset = models.Warehouse.objects.select_related("product").filter(quantity__gt=0)
