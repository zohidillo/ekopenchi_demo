from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.translation import gettext as _

from src.apps.core.forms.auth.login import CustomLoginForm

LOCKOUT_MESSAGE = "Ko'p marta noto'g'ri urinish. 15 daqiqadan keyin qayta urinib ko'ring."


def lockout_response(request, credentials=None, *args, **kwargs):
    """django-axes lockout answer (AXES_LOCKOUT_CALLABLE): the normal login page with an error toast, JSON for the API."""
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": _(LOCKOUT_MESSAGE)}, status=429)
    username = (credentials or {}).get("username", "")
    form = CustomLoginForm(request=request, initial={"username": username})
    messages.error(request, _(LOCKOUT_MESSAGE))
    return render(request, "auth/login.html", {"form": form}, status=429)
