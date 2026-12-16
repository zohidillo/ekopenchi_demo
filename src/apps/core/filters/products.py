from django.utils.translation import gettext_lazy
import src.documents.models as models
import src.core.models as core_models

import django_filters
from django.forms import TextInput, NumberInput, Select


class ProductFilter(django_filters.FilterSet):
    name = django_filters.CharFilter(
        lookup_expr='icontains', field_name='name', label=gettext_lazy('Qidirish'),
        widget=TextInput(attrs={'class': "input input-bordered w-full"})
    )
    category = django_filters.ModelChoiceFilter(
        queryset=core_models.ProductCategory.objects.all(),
        field_name='category',
        label=gettext_lazy('Category'),
        empty_label=gettext_lazy('Kategoriyani tanlang'),
        widget=Select(attrs={'class': "select select-bordered w-full"})
    )
    measurement = django_filters.ModelChoiceFilter(
        queryset=core_models.ProductMeasurement.objects.all(),
        field_name='measurement',
        label=gettext_lazy('Measurement'),
        empty_label=gettext_lazy('O\'lchov birligni tanlang'),
        widget=Select(attrs={'class': "select select-bordered w-full"})
    )

    class Meta:
        model = core_models.Product
        fields = ("name", "category", "measurement")
