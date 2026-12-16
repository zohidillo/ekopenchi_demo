"""CRM "Sayt -> Arizalar" (superusers only; a seller gets 403): the "call me back" leads of the public site.

The list (20 per page, status tabs with their counts and this month's numbers from one aggregate, the deliveries
prefetched: a constant number of queries whatever the page holds) and the detail page: the drawing (calc.js "view"
mode, and the bot's PNG to download), the price then and now, "Sinab ko'rish" with the same construction, the
status buttons (src/services/site_leads.py:set_status, so the bot's messages are edited too), the internal note,
"Haridor qilish" / linking an existing customer with the same phone, the bot deliveries with "Qayta yuborish", and
deleting the lead (personal data: the owner must be able to remove it)."""
import json
import re
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Count, Func, Prefetch, Q, Value
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, ListView

import src.core.models as models
from src.apps.core.forms.site import SiteLeadFilterForm, SiteLeadNoteForm
from src.apps.core.views.site import SuperuserRequiredMixin, superuser_required
from src.core.models.site import normalize_uz_phone
from src.services import site_leads
from src.services.calculator import pricing, render

Lead = models.SiteLead
Delivery = models.SiteLeadDelivery
LEADS_URL = "/site/leads/"
STATUS_BADGES = {"new": "badge-primary", "contacted": "badge-info", "agreed": "badge-success",
                 "rejected": "badge-neutral"}


def lead_url(pk):
    return f"{LEADS_URL}{pk}/"


def with_deliveries(queryset):
    deliveries = Delivery.objects.only("id", "lead_id", "status")
    return queryset.select_related("work", "customer").prefetch_related(Prefetch("deliveries", queryset=deliveries))


def lead_numbers():
    """The tab counts (all time) and this month's new / agreed / rejected: one aggregate query."""
    month = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    this_month = Q(added_at__gte=month)
    numbers = Lead.objects.aggregate(
        all=Count("pk"),
        **{status: Count("pk", filter=Q(status=status)) for status in Lead.Status.values},
        month_new=Count("pk", filter=this_month),
        month_agreed=Count("pk", filter=this_month & Q(status=Lead.Status.AGREED)),
        month_rejected=Count("pk", filter=this_month & Q(status=Lead.Status.REJECTED)),
    )
    numbers["month_rate"] = round(100 * numbers["month_agreed"] / numbers["month_new"]) if numbers["month_new"] else 0
    return numbers


class SiteLeadListView(SuperuserRequiredMixin, ListView):
    template_name = "pages/site/leads/list.html"
    context_object_name = "leads"
    paginate_by = 20

    def get_queryset(self):
        self.filter_form = SiteLeadFilterForm(self.request.GET or None)
        queryset = Lead.objects.all()
        if self.filter_form.is_valid():
            data = self.filter_form.cleaned_data
            if data["status"]:
                queryset = queryset.filter(status=data["status"])
            if data["source"]:
                queryset = queryset.filter(source=data["source"])
            if data["date_from"]:
                queryset = queryset.filter(added_at__date__gte=data["date_from"])
            if data["date_to"]:
                queryset = queryset.filter(added_at__date__lte=data["date_to"])
            query = " ".join(data["q"].split())
            if query:
                digits = re.sub(r"\D", "", query)
                match = Q(name__icontains=query)
                if len(digits) >= 3:
                    match |= Q(phone__contains=digits[-9:])
                queryset = queryset.filter(match)
        return with_deliveries(queryset).order_by("-added_at", "-id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        numbers = lead_numbers()
        status = self.filter_form.cleaned_data.get("status", "") if self.filter_form.is_bound and \
            self.filter_form.is_valid() else ""
        params = self.request.GET.copy()
        params.pop("page", None)
        tabs = []
        for value, label in (("", "Hammasi"),) + tuple(Lead.Status.choices):
            params["status"] = value
            query = "&".join(f"{k}={v}" for k, v in params.items() if v)
            tabs.append({"value": value, "label": label, "count": numbers["all" if not value else value],
                         "url": f"{LEADS_URL}?{query}" if query else LEADS_URL, "active": value == status})
        context.update(filter_form=self.filter_form, numbers=numbers, tabs=tabs, status_badges=STATUS_BADGES,
                       filtered=any(v for k, v in self.request.GET.items() if k not in ("page", "status")))
        return context


def same_phone_customer(lead):
    """An existing customer whose phone is the lead's phone (however it was typed in the CRM), or None. One query."""
    tail = lead.phone[-9:]
    digits = Func("phone_number", Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
    candidates = (models.Customer.objects.annotate(phone_only=digits).filter(phone_only__endswith=tail)
                  .order_by("id").only("id", "first_name", "last_name", "phone_number")[:10])
    return next((c for c in candidates if normalize_uz_phone(c.phone_number or "") == lead.phone), None)


class SiteLeadDetailView(SuperuserRequiredMixin, DetailView):
    template_name = "pages/site/leads/detail.html"
    context_object_name = "lead"

    def get_queryset(self):
        deliveries = Delivery.objects.select_related("recipient").order_by("id")
        return Lead.objects.select_related("work", "customer").prefetch_related(
            Prefetch("deliveries", queryset=deliveries))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        lead = self.object
        current = None
        if lead.construction:
            result = pricing.estimate(render.as_construction(lead.construction))
            current = result.price if result.ok else None
        context.update(
            construction_json=json.dumps(lead.construction) if lead.construction else "",
            current_price=current,
            price_changed=lead.construction is not None and current != (
                int(lead.estimate_price) if lead.estimate_price is not None else None),
            statuses=[(value, label) for value, label in Lead.Status.choices if value != lead.status],
            status_badges=STATUS_BADGES,
            note_form=SiteLeadNoteForm(instance=lead),
            same_phone=None if lead.customer_id else same_phone_customer(lead),
            new_customer_url="/customers/create?" + urlencode(
                {"name": lead.name, "phone": lead.phone, "next": lead_url(lead.pk)}),
        )
        return context


def _lead_or_404(pk):
    return get_object_or_404(Lead, pk=pk)


@require_POST
@superuser_required
def lead_status_view(request, pk):
    lead = _lead_or_404(pk)
    status = request.POST.get("status", "")
    if status not in Lead.Status.values:
        messages.error(request, "Holat noto'g'ri. Sahifani yangilab, qaytadan tanlang.")
    elif site_leads.set_status(lead, status, by_name=request.user.get_username()):
        messages.success(request, f"Holat: {lead.get_status_display()}. Botdagi xabarlar ham yangilanadi.")
    return redirect(lead_url(lead.pk))


@require_POST
@superuser_required
def lead_note_view(request, pk):
    lead = _lead_or_404(pk)
    form = SiteLeadNoteForm(request.POST, instance=lead)
    if form.is_valid():
        row = form.save(commit=False)
        row.modified_by = request.user
        row.save(update_fields=["admin_note", "modified_by", "updated_at"])
        messages.success(request, "Izoh saqlandi")
    else:
        messages.error(request, "Izohni saqlab bo'lmadi.")
    return redirect(lead_url(lead.pk))


@require_POST
@superuser_required
def lead_customer_view(request, pk):
    """"Bog'lash": link an existing customer (the same-phone suggestion or the combobox)."""
    lead = _lead_or_404(pk)
    customer_id = request.POST.get("customer_id", "")
    customer = models.Customer.objects.filter(pk=int(customer_id)).first() if customer_id.isdigit() else None
    if customer is None:
        messages.error(request, "Haridor topilmadi. Ro'yxatdan qaytadan tanlang.")
    else:
        Lead.objects.filter(pk=lead.pk).update(customer=customer, updated_at=timezone.now())
        messages.success(request, f"Ariza haridorga bog'landi: {customer.get_full_name or customer.pk}")
    return redirect(lead_url(lead.pk))


@require_POST
@superuser_required
def lead_resend_view(request, pk, delivery_pk):
    """"Qayta yuborish": a failed or blocked delivery goes back to the bot's queue."""
    lead = _lead_or_404(pk)
    count = Delivery.objects.filter(pk=delivery_pk, lead=lead, status__in=(
        Delivery.STATUS_FAILED, Delivery.STATUS_BLOCKED)).update(
        status=Delivery.STATUS_PENDING, attempts=0, next_attempt_at=timezone.now(), last_error="",
        updated_at=timezone.now())
    if count:
        messages.success(request, "Qayta yuborish navbatga qo'yildi: bot internet bo'lsa bir daqiqada yuboradi.")
    else:
        messages.error(request, "Faqat yuborilmagan yoki bloklangan xabarni qayta yuborish mumkin.")
    return redirect(lead_url(lead.pk))


@require_POST
@superuser_required
def lead_delete_view(request, pk):
    lead = _lead_or_404(pk)
    number = lead.pk
    lead.delete()
    site_leads.clear_new_count()
    messages.success(request, f"Ariza #{number} o'chirildi")
    return redirect(LEADS_URL)


@superuser_required
def lead_drawing_view(request, pk):
    """The bot's PNG of the lead's drawing ("Rasmni yuklab olish")."""
    lead = _lead_or_404(pk)
    if not lead.construction:
        return HttpResponse(status=404)
    response = HttpResponse(render.render_png(lead.construction, label=lead.model_label), content_type="image/png")
    response["Content-Disposition"] = f'inline; filename="ariza-{lead.pk}.png"'
    return response
