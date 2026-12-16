from django.utils.translation import gettext_lazy
import django_filters
from django.db.models import Q
from django.forms import TextInput
from src.core.models import Customer


class CustomerFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method='filter_by_all_fields',
        label=gettext_lazy('Qidirish'),
        widget=TextInput(attrs={'placeholder': gettext_lazy('Ism, familiya yoki telefon'), 'class': 'input input-bordered w-full'})
    )

    telegram = django_filters.ChoiceFilter(
        method="filter_by_telegram",
        label=gettext_lazy("Telegram"),
        choices=(("linked", "Ulangan"), ("unlinked", "Ulanmagan"), ("blocked", "Botni bloklagan")),
        empty_label=gettext_lazy("Hammasi"),
    )

    class Meta:
        model = Customer
        fields = ['search', 'telegram']

    def filter_by_telegram(self, queryset, name, value):
        """Uses tg_linked / tg_blocked annotated by the list view (CustomerListView.get_queryset)."""
        if value == "linked":
            return queryset.filter(tg_linked=True)
        if value == "unlinked":
            return queryset.filter(tg_linked=False)
        if value == "blocked":
            return queryset.filter(tg_blocked=True)
        return queryset

    def filter_by_all_fields(self, queryset, name, value):
        return queryset.filter(
            Q(first_name__icontains=value) |
            Q(last_name__icontains=value) |
            Q(phone_number__icontains=value)
        )
