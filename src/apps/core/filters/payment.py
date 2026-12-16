from django.utils.translation import gettext_lazy
import src.documents.models as models
import src.core.models as core_models

import django_filters
from django.forms import TextInput, NumberInput, Select, DateInput


class PaymentFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        lookup_expr='icontains', label=gettext_lazy('Qidirish'), field_name='doc_order__waybill_number',
        widget=TextInput(attrs={'class': 'input input-bordered w-full', 'placeholder': gettext_lazy('Search')})
    )
    customer = django_filters.ModelChoiceFilter(
        queryset=core_models.Customer.objects.all(),
        field_name='customer',
        label=gettext_lazy('Haridorlar'),
        empty_label=gettext_lazy('Haridorni tanlang'),
        widget=Select(attrs={"class": "select select-bordered w-full"}),
    )
    payment_type = django_filters.ChoiceFilter(
        field_name='payment_type',
        choices=core_models.CONSTANTS.PAYMENT_TYPE.CHOICES,
        widget=Select(attrs={"class": "select select-bordered w-full"}),
    )
    old_debt = django_filters.BooleanFilter(
        field_name='old_debt',
        label=gettext_lazy('Eski qarz'),
        widget=Select(attrs={'class': 'select select-bordered w-full'}, choices=[
            ('', 'Tanlang'),
            ('true', 'Ha'),
            ('false', 'Yo\'q'),
        ])
    )

    added_at__gte = django_filters.DateFilter(
        field_name='added_at', lookup_expr='gte', label=gettext_lazy("Boshlanish sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )
    added_at__lte = django_filters.DateFilter(
        field_name='added_at', lookup_expr='lte', label=gettext_lazy("Tugash sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )

    class Meta:
        model = core_models.PaymentHistory
        fields = ("search", "customer", 'payment_type', "old_debt", "added_at__gte", "added_at__lte")


class OrganizationPaymentFilter(django_filters.FilterSet):
    doc_purchase = django_filters.ModelChoiceFilter(
        queryset=models.DocPurchase.objects.all(),
        field_name='doc_purchase',
        label=gettext_lazy('Harid'),
        empty_label=gettext_lazy('Haridni tanlang'),
        widget=Select(attrs={"class": "select select-bordered w-full"}),
    )
    payment_type = django_filters.ChoiceFilter(
        field_name='payment_type',
        choices=core_models.CONSTANTS.PAYMENT_TYPE.CHOICES,
        widget=Select(attrs={"class": "select select-bordered w-full"}),
    )
    added_at__gte = django_filters.DateFilter(
        field_name='added_at', lookup_expr='gte', label=gettext_lazy("Boshlanish sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )
    added_at__lte = django_filters.DateFilter(
        field_name='added_at', lookup_expr='lte', label=gettext_lazy("Tugash sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )

    class Meta:
        model = core_models.OrganizationPaymentHistory
        fields = ("doc_purchase", "payment_type")


class ManualDebtFilter(django_filters.FilterSet):
    customer = django_filters.ModelChoiceFilter(
        queryset=core_models.Customer.objects.all(),
        field_name='customer',
        label=gettext_lazy('Haridorlar'),
        empty_label=gettext_lazy('Haridorni tanlang'),
        widget=Select(attrs={"class": "select select-bordered w-full"}),
    )
    debt_date_after = django_filters.DateFilter(
        field_name='debt_date', lookup_expr='gte', label=gettext_lazy("Boshlanish sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )
    debt_date_before = django_filters.DateFilter(
        field_name='debt_date', lookup_expr='lte', label=gettext_lazy("Tugash sanasi"),
        widget=DateInput(attrs={'type': 'date', 'class': 'input input-bordered w-full'})
    )

    class Meta:
        model = core_models.CustomerManualDebt
        fields = ("customer", "debt_date_after", "debt_date_before")
