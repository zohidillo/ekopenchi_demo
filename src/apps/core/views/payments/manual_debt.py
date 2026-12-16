from django.utils.translation import gettext
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from django.views.generic import ListView
from django_filters.views import FilterView

import src.core.models as models
import src.apps.core.forms as forms
import src.apps.core.filters as filters
from src.apps.core.forms.base import FORM_ERROR_SUMMARY
from src.services.manual_debt import create_manual_debt, delete_manual_debt
from src.apps.core.views.mixins import SortableListMixin, safe_next_url
from src.apps.core.views.payments.customer import customer_from_query, form_for_customer

LIST_URL = "/payments/manual-debt/list"
FORM_TEMPLATE = "pages/payments/manual_debt/form.html"


class ManualDebtListView(SortableListMixin, FilterView, ListView):
    ORDERING_FIELDS = {
        "debt_date": "debt_date",
        "customer__first_name": "customer__first_name",
        "amount": "amount",
    }
    model = models.CustomerManualDebt
    queryset = models.CustomerManualDebt.objects.select_related("customer", "created_by")
    paginate_by = 20
    filterset_class = filters.ManualDebtFilter
    template_name = "pages/payments/manual_debt/list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["total_amount"] = self.object_list.aggregate(
            total=Coalesce(Sum("amount"), Decimal("0")))["total"]
        return context


def create_manual_debt_view(request):
    """?customer=<id> chooses the customer (the customer page button), ?next=<path> is where a saved debt returns to
    (kept through a failed POST as a hidden field)."""
    next_url = safe_next_url(request)
    if request.method == "POST":
        form = forms.CustomerManualDebtForm(request.POST)
        if form.is_valid():
            try:
                create_manual_debt(
                    customer=form.cleaned_data["customer"],
                    amount=form.cleaned_data["amount"],
                    debt_date=form.cleaned_data["debt_date"],
                    note=form.cleaned_data["note"],
                    user=request.user,
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, gettext("Qarz qo'shildi"))
                return redirect(next_url or LIST_URL)
        else:
            messages.error(request, FORM_ERROR_SUMMARY)
    else:
        customer = customer_from_query(request.GET)
        form = (form_for_customer(forms.CustomerManualDebtForm, customer) if customer is not None
                else forms.CustomerManualDebtForm())
    return render(request, FORM_TEMPLATE, {"form": form, "next_url": next_url})


@require_POST
def delete_manual_debt_view(request, pk):
    manual_debt = get_object_or_404(models.CustomerManualDebt.objects.select_related("customer"), pk=pk)
    new_total = delete_manual_debt(manual_debt=manual_debt, user=request.user)
    messages.success(request, gettext("Qarz o'chirildi"))
    if new_total < 0:
        messages.warning(request, gettext("Diqqat: haridor balansida %(amount)s so'm ortiqcha to'lov qoldi.")
                         % {"amount": abs(new_total)})
    return redirect(LIST_URL)
