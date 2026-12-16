"""Public calculator (/kalkulyator/): the constructor page and its price endpoint.

The endpoint takes the construction the browser built (static/js/calc.js), checks it strictly (8 KB body, the rules
of src/services/calculator/schema.py with the size limits of the settings), rate-limits it per IP and answers with
the final rounded price only: never a material, a quantity, a unit price, the markup or the cost price. Both are 404
while SiteSettings.calc_enabled is off; the admin's "Sinab ko'rish" page has its own endpoint."""
import json
import time

from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

import src.core.models as core_models
from src.apps.public.views import PublicPageMixin
from src.core.client_ip import client_ip
from src.services import site_leads
from src.services.calculator import pricing, schema

MAX_BODY_BYTES = 8 * 1024
RATE_LIMIT = 60  # requests per IP per minute
RATE_WINDOW = 60
ENDPOINT = "/kalkulyator/narx/"

BODY_TOO_LARGE = "So'rov juda katta."
BAD_JSON = "So'rov noto'g'ri: chizma ma'lumoti o'qilmadi. Sahifani yangilab, qaytadan urinib ko'ring."
TOO_MANY = "Juda ko'p so'rov. Bir daqiqadan keyin qaytadan urinib ko'ring."
DISABLED = "Kalkulyator hozircha ishlamayapti."


# the edit sheet's button text and the drawing's aria-label words, per opening (calc.js "labels")
OPEN_LABELS = {
    "fixed": ("Ochilmaydi", "ochilmaydi"),
    "turn_left": ("Ochiladi (chap oshiq)", "yon tomonga ochiladi, tutqich o'ngda"),
    "turn_right": ("Ochiladi (o'ng oshiq)", "yon tomonga ochiladi, tutqich chapda"),
    "tilt_turn_left": ("Ochilib-qiyalaydi (chap)", "ochiladi va qiyalaydi, tutqich o'ngda"),
    "tilt_turn_right": ("Ochilib-qiyalaydi (o'ng)", "ochiladi va qiyalaydi, tutqich chapda"),
    "tilt": ("Fortochka", "fortochka, tepadan qiyalaydi"),
    "door_left": ("Eshik (chap oshiq)", "eshik, tutqich o'ngda"),
    "door_right": ("Eshik (o'ng oshiq)", "eshik, tutqich chapda"),
}


def limits(site):
    return {"min_side": site.calc_min_side_mm, "max_width": site.calc_max_width_mm,
            "max_height": site.calc_max_height_mm, "min_leaf": site.calc_min_leaf_mm}


def calc_config(site, templates, endpoint, mode="public"):
    """What calc.js needs (json_script "calc-config"): no prices, no materials. "lead": the "call me back" dialog's
    fresh form token (public mode, leads on)."""
    config = {"mode": mode, "endpoint": endpoint, "limits": limits(site), "labels": OPEN_LABELS, "templates": templates,
              "note": site.calc_note, "phones": site.calc_phones, "telegram": site.telegram_url}
    if mode == "public" and site.leads_enabled:
        config["lead"] = {"endpoint": "/ariza/", "t": site_leads.lead_token()}
    return config


def active_templates():
    """The active ready models (one query), as calc.js reads them."""
    return list(core_models.CalcTemplate.objects.filter(is_active=True).order_by("kind", "position", "id")
                .values("id", "name", "kind", "structure"))


def rate_limited(request):
    """True after RATE_LIMIT requests from this IP in the current minute (the Django cache; per process with the
    default local-memory cache)."""
    key = f"calc-rate:{client_ip(request)}:{int(time.time() // RATE_WINDOW)}"
    cache.add(key, 0, RATE_WINDOW + 5)
    try:
        return cache.incr(key) > RATE_LIMIT
    except ValueError:  # the key expired between add() and incr()
        cache.set(key, 1, RATE_WINDOW + 5)
        return False


def read_construction(request):
    """The JSON body (dict, list, ...) or a JsonResponse error: 413 over 8 KB, 400 when it is not JSON."""
    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        declared = 0
    if declared > MAX_BODY_BYTES:
        return JsonResponse({"ok": False, "error": BODY_TOO_LARGE}, status=413)
    body = request.read(MAX_BODY_BYTES + 1)
    if len(body) > MAX_BODY_BYTES:
        return JsonResponse({"ok": False, "error": BODY_TOO_LARGE}, status=413)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return JsonResponse({"ok": False, "error": BAD_JSON, "path": ""}, status=400)


def answer(site, result):
    """The visitor's answer: exactly these keys (test_calculator_public.py checks the key sets)."""
    if result.ok:
        return {"ok": True, "price": result.price, "price_text": result.price_text, "note": site.calc_note,
                "phones": site.calc_phones}
    return {"ok": False, "reason": result.reason, "note": site.calc_note, "phones": site.calc_phones}


@require_POST
def price_view(request):
    site = core_models.SiteSettings.get_solo(request)
    if not (site.calc_enabled and site.is_site_enabled):
        return JsonResponse({"ok": False, "error": DISABLED}, status=404)
    if rate_limited(request):
        return JsonResponse({"ok": False, "error": TOO_MANY}, status=429)
    data = read_construction(request)
    if isinstance(data, JsonResponse):
        return data
    try:
        construction = schema.validate(data, site)
    except schema.ConstructionError as error:
        return JsonResponse({"ok": False, "error": error.message, "path": error.path}, status=400)
    return JsonResponse(answer(site, pricing.estimate(construction, site=site)))


class CalculatorEnabledMixin:
    def dispatch(self, request, *args, **kwargs):
        if not core_models.SiteSettings.get_solo(request).calc_enabled:
            raise Http404
        return super().dispatch(request, *args, **kwargs)


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CalculatorView(PublicPageMixin, CalculatorEnabledMixin, TemplateView):
    """The constructor page: settings (1 query) + the active templates (1 query)."""

    template_name = "public/calculator.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        site = context["site"]
        context["calc_config"] = calc_config(site, active_templates(), ENDPOINT)
        context["calc_limits"] = limits(site)
        context["lead_token"] = context["calc_config"].get("lead", {}).get("t", "")
        return context
