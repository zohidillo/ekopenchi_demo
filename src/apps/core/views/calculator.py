"""CRM "Sayt -> Kalkulyator" (superusers only; a seller gets 403): the calculator's settings and readiness
checklist, its material lines (CalcComponent), its ready models (CalcTemplate, drawn in the same constructor as the
public page) and "Sinab ko'rish": the constructor with the full price breakdown, which works while the public
calculator is still off."""
import json

from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, ListView, UpdateView

import src.core.models as models
from src.apps.core.forms.base import FORM_ERROR_SUMMARY
# by name: src/apps/core/__init__.py star-imports leave src.apps.core.forms pointing at django.forms
from src.apps.core.forms.calculator import CalcComponentForm, CalcSettingsForm, CalcTemplateForm
from src.apps.core.views.site import SuperuserRequiredMixin, superuser_required
from src.apps.public.calculator import active_templates, calc_config, read_construction
from src.services.calculator import pricing, schema

OVERVIEW_URL = "/site/calculator/"
COMPONENTS_URL = "/site/calculator/components/"
TEMPLATES_URL = "/site/calculator/templates/"
ESTIMATE_URL = "/site/calculator/estimate/"


@superuser_required
def calculator_view(request):
    """Settings + "Tayyorlik" + counts of the materials and models."""
    site = models.SiteSettings.get_solo(request)
    readiness = pricing.readiness(site)
    if request.method == "POST":
        form = CalcSettingsForm(request.POST, instance=site, readiness=readiness)
        if form.is_valid():
            row = form.save(commit=False)
            row.modified_by = request.user
            row.save()
            messages.success(request, "Kalkulyator sozlamalari saqlandi")
            return redirect(OVERVIEW_URL)
        messages.error(request, FORM_ERROR_SUMMARY)
    else:
        form = CalcSettingsForm(instance=site, readiness=readiness)
    components = models.CalcComponent.objects.aggregate(total=Count("id"), active=Count("id", filter=Q(is_active=True)))
    template_counts = {row["kind"]: row for row in models.CalcTemplate.objects.values("kind").annotate(
        total=Count("id"), active=Count("id", filter=Q(is_active=True))).order_by()}
    kinds = []
    for kind, label in models.KIND_CHOICES:
        count = template_counts.get(kind, {"total": 0, "active": 0})
        kinds.append((kind, label, count["active"], count["total"] - count["active"]))
    return render(request, "pages/site/calculator/overview.html", {
        "form": form, "site": site, "readiness": readiness, "ready": all(ok for ok, _t, _p in readiness),
        "components": components, "kinds": kinds, "public_site_url": settings.PUBLIC_SITE_URL})


# ---------- materials ----------

class CalcComponentListView(SuperuserRequiredMixin, ListView):
    template_name = "pages/site/calculator/components_list.html"
    context_object_name = "components"
    paginate_by = 20

    def get_queryset(self):
        return models.CalcComponent.objects.select_related("product").order_by("group", "position", "id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        rows = list(context["components"])
        prices = pricing.product_prices(c.product_id for c in rows if c.price_source == "product")
        for component in rows:
            component.current_price = pricing.unit_price(component, prices)
        context["components"] = rows
        return context


class CalcComponentFormMixin(SuperuserRequiredMixin):
    model = models.CalcComponent
    form_class = CalcComponentForm
    template_name = "pages/site/calculator/component_form.html"

    def form_valid(self, form):
        component = form.save(commit=False)
        if component.pk is None:
            component.created_by = self.request.user
        component.modified_by = self.request.user
        component.save()
        messages.success(self.request, f"Material saqlandi: {component.name}")
        return redirect(COMPONENTS_URL)

    def form_invalid(self, form):
        messages.error(self.request, FORM_ERROR_SUMMARY)
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        component = context.get("object")
        if component is not None and component.pk and component.price_source == "product" and component.product_id:
            context["current_price"] = pricing.product_prices([component.product_id]).get(component.product_id)
        return context


class CalcComponentCreateView(CalcComponentFormMixin, CreateView):
    pass


class CalcComponentUpdateView(CalcComponentFormMixin, UpdateView):
    pass


@require_POST
@superuser_required
def calc_component_delete_view(request, pk):
    component = get_object_or_404(models.CalcComponent, pk=pk)
    name = component.name
    component.delete()
    messages.success(request, f"Material o'chirildi: {name}")
    return redirect(COMPONENTS_URL)


# ---------- ready models ----------

class CalcTemplateListView(SuperuserRequiredMixin, ListView):
    template_name = "pages/site/calculator/templates_list.html"
    context_object_name = "templates"
    paginate_by = 20

    def get_queryset(self):
        return models.CalcTemplate.objects.order_by("kind", "position", "id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for template in context["templates"]:
            structure = template.structure if isinstance(template.structure, dict) else {}
            width, height = (int(structure.get(side) or 0) for side in ("width", "height"))
            template.size_text = f"{schema.cm(width)} × {schema.cm(height)} sm"
            template.thumb = json.dumps(structure)
        return context


class CalcTemplateFormMixin(SuperuserRequiredMixin):
    model = models.CalcTemplate
    form_class = CalcTemplateForm
    template_name = "pages/site/calculator/template_form.html"

    def form_valid(self, form):
        template = form.save(commit=False)
        if template.pk is None:
            template.created_by = self.request.user
        template.modified_by = self.request.user
        template.save()
        messages.success(self.request, f"Model saqlandi: {template.name}")
        return redirect(TEMPLATES_URL)

    def form_invalid(self, form):
        messages.error(self.request, FORM_ERROR_SUMMARY)
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        site = models.SiteSettings.get_solo(self.request)
        context.update(site=site, calc_config=calc_config(site, [], "", mode="editor"))
        return context


class CalcTemplateCreateView(CalcTemplateFormMixin, CreateView):
    pass


class CalcTemplateUpdateView(CalcTemplateFormMixin, UpdateView):
    pass


@require_POST
@superuser_required
def calc_template_delete_view(request, pk):
    template = get_object_or_404(models.CalcTemplate, pk=pk)
    name = template.name
    template.delete()
    messages.success(request, f"Model o'chirildi: {name}")
    return redirect(TEMPLATES_URL)


# ---------- "Sinab ko'rish" ----------

@ensure_csrf_cookie
@superuser_required
def calc_test_view(request):
    site = models.SiteSettings.get_solo(request)
    return render(request, "pages/site/calculator/test.html", {
        "site": site, "calc_config": calc_config(site, active_templates(), ESTIMATE_URL, mode="test"),
        "public_site_url": settings.PUBLIC_SITE_URL})


def plain(value):
    """Decimal("30.00") -> "30", Decimal("12.50") -> "12.5" (no exponent)."""
    return format(value.normalize(), "f")


def detailed_answer(result):
    """The admin's breakdown: every line, the subtotal and the markup (never sent by the public endpoint)."""
    data = {"ok": result.ok, "reason": result.reason, "missing": result.missing}
    if not result.ok:
        return data
    data.update(
        price=result.price, price_text=result.price_text, subtotal=str(result.subtotal),
        markup_percent=plain(result.markup_percent), markup_amount=str(result.markup_amount),
        total=str(result.total),
        lines=[{
            "name": line.name, "source": line.source, "raw_total": str(line.raw_total),
            "unit_length_m": plain(line.unit_length_m) if line.unit_length_m else None,
            "pieces": line.pieces, "unit_price": str(line.unit_price), "cost": str(line.cost),
            "parts": [{"name": part.name, "key": part.key, "key_label": part.key_label, "quantity": str(part.quantity),
                       "factor": str(part.factor), "waste_percent": plain(part.waste_percent),
                       "raw_total": str(part.raw_total)} for part in line.parts],
        } for line in result.lines],
    )
    return data


@require_POST
@superuser_required
def calc_estimate_view(request):
    """POST a construction -> the detailed estimate (admin only; works while calc_enabled is off)."""
    site = models.SiteSettings.get_solo(request)
    data = read_construction(request)
    if isinstance(data, JsonResponse):
        return data
    try:
        construction = schema.validate(data, site)
    except schema.ConstructionError as error:
        return JsonResponse({"ok": False, "error": error.message, "path": error.path}, status=400)
    return JsonResponse(detailed_answer(pricing.estimate(construction, detailed=True, site=site)))
