import re

from django_filters.views import FilterView
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import ListView, DetailView, CreateView, UpdateView

from django.db.models import Exists, OuterRef, Sum
import src.core.models as models
import src.apps.core.forms as forms
import src.apps.core.filters as filters
from src.apps.core.views.customers.telegram import customer_telegram_context
from src.apps.core.views.mixins import SortableListMixin
from src.core.models.site import normalize_uz_phone
from src.core.templatetags.site_tags import uz_phone
from src.services.customer_debt import debt_breakdown

LEAD_NEXT_RE = re.compile(r"^/site/leads/(\d{1,12})/$")


def with_telegram_state(qs, customer_ref="pk"):
    """tg_linked / tg_blocked of each row's customer: two EXISTS subqueries, no extra query per row."""
    links = models.CustomerTelegram.objects.filter(customer_id=OuterRef(customer_ref))
    return qs.annotate(tg_linked=Exists(links), tg_blocked=Exists(links.filter(is_blocked=True)))


class CustomerListView(SortableListMixin, FilterView, ListView):
    ORDERING_FIELDS = {
        "first_name": "first_name",
        "phone_number": "phone_number",
        "total_debt": "total_debt",  # annotated in get_queryset
    }
    model = models.Customer
    paginate_by = 15
    filterset_class = filters.CustomerFilter
    template_name = "pages/customers/customer/list.html"

    def get_queryset(self):
        qs = super().get_queryset().annotate(
            total_debt=Sum('debts__total_debt')
        ).order_by('-total_debt')
        return with_telegram_state(qs)


LATEST_SHOWN = 10


def latest(queryset, size=LATEST_SHOWN):
    """(the first `size` rows, whether there are more): one query, one extra row tells if a "more" link is needed."""
    rows = list(queryset[:size + 1])
    return rows[:size], len(rows) > size


def debt_card_lines(debt):
    """The lines under the big number of the "Umumiy qarz" card, ready to print: they always add up to debt.total.
    "Qo'shimcha qarzdan" is manual debt not paid yet; the legacy part gets its own line only when it is not 0."""
    show_legacy = debt.legacy != 0
    return {
        "purchases": debt.from_purchases,
        "additional": debt.additional - debt.legacy if show_legacy else debt.additional,
        "legacy": debt.legacy,
        "show_legacy": show_legacy,
        "overpaid": debt.overpaid,
        "empty": debt.total == 0 and debt.from_purchases == 0 and debt.additional == 0,
    }


class CustomerDetailView(DetailView):
    model = models.Customer
    template_name = "pages/customers/customer/detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # one query per block; the template loops must not touch related objects that are not loaded here.
        # The counts are the numbers of the "Moliyaviy yozuvlar" card; the "Ko'proq ko'rish" buttons reuse them.
        payments = self.object.payment_history.select_related("doc_order__customer")
        context["payments"], context["payments_more"] = latest(payments)
        context["payments_count"] = payments.count()
        context["payments_more_url"] = f"{reverse('customer-payment-list')}?customer={self.object.pk}"
        manual_debts = self.object.manual_debts.select_related("created_by")
        context["manual_debts"], context["manual_debts_more"] = latest(manual_debts)
        context["manual_debts_count"] = manual_debts.count()
        context["manual_debts_more_url"] = f"{reverse('manual-debt-list')}?customer={self.object.pk}"
        debt = debt_breakdown(self.object)
        context["debt"] = debt
        context["debt_lines"] = debt_card_lines(debt)
        context.update(customer_telegram_context(self.object, self.request.user))
        return context


class CustomerNotificationListView(ListView):
    """All Telegram messages of one customer ("Ko'proq ko'rish" under the Telegram block of the customer page)."""
    paginate_by = 20
    template_name = "pages/customers/customer/telegram_notifications.html"

    def get_queryset(self):
        self.customer = get_object_or_404(models.Customer, pk=self.kwargs["pk"])
        return (models.CustomerNotification.objects.filter(customer_id=self.customer.pk)
                .select_related("doc_order", "created_by").order_by("-created_at", "-id"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["customer"] = self.customer
        return context


class CustomerCreateView(CreateView):
    """?name=&phone=&next=/site/leads/<pk>/ ("Haridor qilish" on a site lead): the form comes prefilled, and after
    saving the new customer is linked to that lead (admins only) and the lead page opens again."""

    model = models.Customer
    form_class = forms.CustomerForm
    template_name = "pages/customers/customer/forms.html"
    success_url = "/customers/list"

    def get_initial(self):
        initial = super().get_initial()
        name = " ".join(self.request.GET.get("name", "").split())[:200]
        if name:
            initial["first_name"], _, initial["last_name"] = name.partition(" ")
        phone = self.request.GET.get("phone", "").strip()[:20]
        if phone:
            initial["phone_number"] = uz_phone(normalize_uz_phone(phone) or phone)
        return initial

    def lead_id(self):
        match = LEAD_NEXT_RE.match(self.request.GET.get("next", ""))
        return int(match.group(1)) if match and self.request.user.is_superuser else None

    def form_valid(self, form):
        response = super().form_valid(form)
        lead_id = self.lead_id()
        if lead_id and models.SiteLead.objects.filter(pk=lead_id, customer__isnull=True).update(customer=self.object):
            messages.success(self.request, "Haridor qo'shildi va arizaga bog'landi")
            return redirect(f"/site/leads/{lead_id}/")
        return response


class CustomerUpdateView(UpdateView):
    model = models.Customer
    form_class = forms.CustomerForm
    template_name = "pages/customers/customer/forms.html"
    success_url = "/customers/list"
