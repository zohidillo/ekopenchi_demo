from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, JsonResponse
from django.middleware.locale import LocaleMiddleware
from django.shortcuts import redirect, render
from django.utils import translation
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST, require_safe
from django.views.i18n import set_language
from django.views.static import serve

from src.core.demo_auth import DEMO_ROLES, allowed_demo_user


PUBLIC_POST_NAMES = {
    "login", "logout", "demo-login", "set_language", "api-settings-theme",
    "mobile_auth_login", "mobile_auth_refresh", "send_waybill_telegram",
}


class DemoLocaleMiddleware(LocaleMiddleware):
    def process_request(self, request):
        code = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
        language = code if code in dict(settings.LANGUAGES) else settings.LANGUAGE_CODE
        translation.activate(language)
        request.LANGUAGE_CODE = language

    def process_response(self, request, response):
        response = super().process_response(request, response)
        response["X-Ekopen-Edition"] = "portfolio"
        if response.get("Content-Type", "").startswith("text/html"):
            add_never_cache_headers(response)
        return response


class DemoAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        name = request.resolver_match.url_name
        if name and name.startswith("mobile_auth_app_password"):
            return JsonResponse({"detail": _("Demo hisoblarida parolni o‘zgartirib bo‘lmaydi.")}, status=403)
        if not settings.DEMO_READ_ONLY or request.method in {"GET", "HEAD", "OPTIONS"}:
            return None
        if name in PUBLIC_POST_NAMES or (name == "mobile_auth_me" and request.method == "PATCH"):
            return None
        message = _("Ommaviy demoda ma’lumotlar faqat ko‘rish uchun ochiq.")
        if request.path.startswith("/api/"):
            return JsonResponse({"detail": message}, status=403)
        return render(request, "auth/demo_read_only.html", {"detail": message}, status=403)


def demo_context(request):
    return {
        "erp_demo": True,
        "demo_read_only": settings.DEMO_READ_ONLY,
        "demo_theme": request.session.get("erp_theme", "system"),
    }


@login_not_required
@require_POST
def demo_login(request):
    username = request.POST.get("account")
    if username not in DEMO_ROLES:
        return redirect("login")
    user = get_user_model().objects.filter(username=username).first()
    if not allowed_demo_user(user):
        return render(request, "auth/demo_unavailable.html", status=503)
    login(request, user, backend="src.core.demo_auth.DemoModelBackend")
    return redirect("home")


@login_not_required
@require_POST
def demo_language(request):
    return set_language(request)


@require_safe
def profile(request):
    return render(request, "auth/demo_profile.html", {"account": request.user})


@require_safe
def demo_waybill_media(request, pk, language):
    from src.documents.models import DocOrder

    if not DocOrder.objects.filter(pk=pk, is_completed=True).exists():
        raise Http404
    return serve(request, f"docs/waybill-{pk}-{language}.pdf", document_root=settings.MEDIA_ROOT)


def demo_forbidden(request, exception):
    return render(request, "auth/demo_error.html", {"heading": _("Sahifani ochish uchun ruxsat yo‘q")}, status=403)


def demo_csrf_failure(request, reason=""):
    return render(request, "auth/demo_error.html", {
        "heading": _("So‘rovni bajarib bo‘lmadi. Sahifani yangilab, qaytadan urinib ko‘ring."),
    }, status=403)


def demo_not_found(request, exception):
    return render(request, "auth/demo_error.html", {"heading": _("Sahifa topilmadi")}, status=404)


def demo_unavailable(request):
    return render(request, "auth/demo_error.html", {"heading": _("Xizmat vaqtincha ishlamayapti")}, status=500)
