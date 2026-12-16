from django.utils.translation import gettext_lazy
import src.documents.models as models
import src.core.models as core_models

import django_filters
from django.db.models import F, Q
from django.forms import TextInput, Select, DateInput
from django.utils import timezone


class SaleFilter(django_filters.FilterSet):
    waybill_number = django_filters.CharFilter(
        field_name='waybill_number', label=gettext_lazy('Yuk xati raqami'),
        widget=TextInput(attrs={'placeholder': 'YX-XXXX', 'class': 'input input-bordered w-full', "value": "YX-"})
    )

    customer = django_filters.ModelChoiceFilter(
        queryset=core_models.Customer.objects.all(),
        field_name='customer',
        label=gettext_lazy('Haridor'),
        empty_label=gettext_lazy('Haridorni tanlang'),
        widget=Select(attrs={'class': 'select select-bordered w-full'})
    )

    payment_method = django_filters.ChoiceFilter(
        field_name='payment_method',
        choices=core_models.CONSTANTS.DOC_ORDER_PAYMENT_METHOD.CHOICES,
        widget=Select(attrs={'class': 'select select-bordered w-full'})
    )

    payment_status = django_filters.ChoiceFilter(
        field_name='payment_status',
        choices=core_models.CONSTANTS.DOC_ORDER_PAYMENT_STATUS.CHOICES,
        method="filter_payment_status",
        widget=Select(attrs={'class': 'select select-bordered w-full'})
    )

    status = django_filters.ChoiceFilter(
        lookup_expr='icontains', label=gettext_lazy('Holati'),
        choices=core_models.CONSTANTS.DOC_ORDER_STATUS.CHOICES,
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

    # the dashboard "Bugungi savdo" link: sales COMPLETED on that local day (the same rule as daily_summary)
    completed_on = django_filters.DateFilter(method="filter_completed_on", label=gettext_lazy("Yakunlangan sana"))

    def filter_completed_on(self, queryset, name, value):
        from src.services.daily_summary import day_bounds

        start, end = day_bounds(value)
        return queryset.filter(completed_at__gte=start, completed_at__lt=end)

    def filter_payment_status(self, queryset, name, value):
        if value == core_models.CONSTANTS.DOC_ORDER_PAYMENT_STATUS.overdue:
            # the stored "overdue" status is only set when an order is re-saved, so the due date decides here too
            # (the same rule as the dashboard's "Muddati o'tgan" card)
            return queryset.filter(
                Q(payment_status=value)
                | Q(due_date__lt=timezone.localdate(), paid_amount__lt=F("total_sum"))
            )
        return queryset.filter(payment_status=value)

    class Meta:
        model = models.DocOrder
        fields = (
            "waybill_number", "customer", "status", "payment_method",
            "payment_status", "added_at__gte", "added_at__lte", "completed_on"
        )
