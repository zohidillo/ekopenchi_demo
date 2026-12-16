""""Call me back" endpoint of the public site: POST /ariza/ for every form, and the thank-you page /ariza/rahmat/.

The calculator's dialog and the forms with JS send JSON (8 KB at most, the calculator's reader) and get exactly
{"ok": true, "message": ...} or {"ok": false, "error": ..., "field": ...} (400 / 429). The home and work forms also
work without JS: a normal form POST answers with a 303 to /ariza/rahmat/, or shows the same page again with the
error under its field and the typed values kept. Everything is checked by src/services/site_leads.py:create_lead();
the answer never carries a lead id, a recipient or a price. 404 while SiteSettings.leads_enabled is off. Query
budget (test_site_leads_public.py): the settings row + create_lead() = 6 at most."""
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

import src.core.models as core_models
from src.apps.public.calculator import BAD_JSON, BODY_TOO_LARGE, MAX_BODY_BYTES, TOO_MANY, rate_limited, read_construction
from src.apps.public.views import HomeView, PublicPageMixin, WorkDetailView
from src.services import site_leads

DISABLED = "Ariza qabul qilish hozircha o'chirilgan. Iltimos, qo'ng'iroq qiling."
THANKS_URL = "/ariza/rahmat/"
FIELDS = ("name", "phone", "comment")


def json_answer(ok, *, message="", error="", field="", status=200):
    """The only two shapes the browser ever gets."""
    if ok:
        return JsonResponse({"ok": True, "message": message}, status=status)
    return JsonResponse({"ok": False, "error": error, "field": field}, status=status)


def form_values(post):
    return {name: str(post.get(name, ""))[:600] for name in FIELDS}


def rerender(request, site, data, result):
    """The page the form came from (home or the work page) again: the error under its field, the values kept."""
    context = {"lead_values": form_values(data), "lead_errors": {}, "lead_error": ""}
    if result.field in FIELDS:
        context["lead_errors"][result.field] = result.error
    else:
        context["lead_error"] = result.error
    work = None
    if data.get("source") == core_models.SiteLead.Source.WORK:
        work_id = str(data.get("work_id") or "")
        work = core_models.SiteWork.objects.filter(pk=int(work_id), is_published=True).first() \
            if work_id.isdigit() and len(work_id) <= 12 else None
    try:
        if work is not None:
            view = WorkDetailView()
            view.setup(request, pk=work.pk, slug=work.slug)
            view.object = view.get_object()
            page = view.get_context_data(object=view.object)
            template = view.template_name
        else:
            view = HomeView()
            view.setup(request)
            page = view.get_context_data()
            template = view.template_name
    except Http404:  # the work was hidden meanwhile: the home page's form
        view = HomeView()
        view.setup(request)
        page, template = view.get_context_data(), view.template_name
    page.update(context)
    return render(request, template, page, status=result.status)


@require_POST
def lead_view(request):
    site = core_models.SiteSettings.get_solo(request)
    is_json = request.content_type == "application/json"
    if not (site.leads_enabled and site.is_site_enabled):
        if is_json:
            return json_answer(False, error=DISABLED, status=404)
        raise Http404
    if rate_limited(request):
        return json_answer(False, error=TOO_MANY, status=429) if is_json else HttpResponse(TOO_MANY, status=429)
    if is_json:
        data = read_construction(request)
        if isinstance(data, JsonResponse):
            too_large = data.status_code == 413
            return json_answer(False, error=BODY_TOO_LARGE if too_large else BAD_JSON, status=data.status_code)
        if not isinstance(data, dict):
            return json_answer(False, error=BAD_JSON, status=400)
    else:
        try:
            declared = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            declared = 0
        if declared > MAX_BODY_BYTES:
            return HttpResponse(BODY_TOO_LARGE, status=413, content_type="text/plain; charset=utf-8")
        data = {key: request.POST.get(key) for key in request.POST}
    source = str(data.get("source") or "")
    result = site_leads.create_lead(source=source, data=data, request_meta=site_leads.request_meta(request), site=site)
    if is_json:
        if result.ok:
            return json_answer(True, message=site.lead_success_text)
        return json_answer(False, error=result.error, field=result.field, status=result.status)
    if result.ok:
        return HttpResponseRedirect(THANKS_URL, status=303)
    return rerender(request, site, data, result)


class LeadThanksView(PublicPageMixin, TemplateView):
    """After a form POST without JS: the success text and the phones."""

    template_name = "public/lead_thanks.html"
