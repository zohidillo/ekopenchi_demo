from django.utils.translation import gettext_lazy
import src.documents.models as models
import src.core.models as core_models

import django_filters
from django_filters.widgets import RangeWidget
from django.forms import TextInput, Select, DateInput


class DocumentPurchaseFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        lookup_expr='icontains', field_name='supplier', label=gettext_lazy('Qidirish'),
        widget=TextInput(attrs={'placeholder': gettext_lazy('Qidirish'), "class": "input input-bordered w-full"})
    )
    status = django_filters.ChoiceFilter(
        lookup_expr='icontains', label=gettext_lazy('Holati'),
        choices=core_models.CONSTANTS.DOC_PURCHASE_STATUS.CHOICES,
        widget=Select(attrs={"class": "select select-bordered w-full"})
    )

    added_at__gte = django_filters.DateFilter(
        field_name='added_at', lookup_expr='date__gte', label=gettext_lazy("Boshlanish sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )
    added_at__lte = django_filters.DateFilter(
        field_name='added_at', lookup_expr='date__lte', label=gettext_lazy("Tugash sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )

    class Meta:
        model = models.DocPurchase
        fields = ["search", "status", "added_at__gte", "added_at__lte"]
