from django.utils.translation import gettext_lazy
import src.documents.models as models
import src.core.models as core_models

import django_filters
from django.forms import TextInput, NumberInput, Select


class WarehouseFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        lookup_expr='icontains', field_name='product__name', label=gettext_lazy('Mahsulot nomi'),
        widget=TextInput(attrs={'placeholder': gettext_lazy('Mahsulot nomi'), 'class': "input input-bordered w-full"})
    )
    category = django_filters.ModelChoiceFilter(
        queryset=core_models.ProductCategory.objects.all(),
        field_name="product__category",
        label=gettext_lazy("Kategoriya"),
        empty_label=gettext_lazy("Barcha kategoriyalar"),
        widget=Select(attrs={'class': 'select select-bordered w-full'})
    )

    min_quantity = django_filters.NumberFilter(
        field_name="quantity", lookup_expr='gte', label="Qoldiq, kamida",
        widget=NumberInput(attrs={'class': 'input input-bordered w-full'})
    )
    max_quantity = django_filters.NumberFilter(
        field_name="quantity", lookup_expr='lte', label=gettext_lazy("Qoldiq, ko'pi bilan"),
        widget=NumberInput(attrs={'class': 'input input-bordered w-full'})
    )

    class Meta:
        model = models.Warehouse
        fields = ["search", 'category', 'min_quantity', 'max_quantity']
