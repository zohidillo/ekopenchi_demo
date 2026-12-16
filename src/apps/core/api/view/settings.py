from django.conf import settings
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from src.apps.core.api.errors import UniformErrorsMixin, error_response
from src.core.models import CustomUser

THEME_ERROR = "Tema faqat light, dark yoki system bo'lishi mumkin."


class ThemeAPIView(UniformErrorsMixin, APIView):
    """POST /api/settings/theme/ {"theme": "light" | "dark" | "system"} -> {"theme": ...}.
    Stores the choice on CustomUser.theme (the field already exists, no migration); the page switches without a
    reload, the value is the source of truth for the next page load (templates/base.html)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        theme = request.data.get("theme")
        if theme not in CustomUser.Theme.values:
            return error_response(THEME_ERROR, {"theme": [THEME_ERROR]})
        if getattr(settings, "ERP_DEMO", False):
            request.session["erp_theme"] = theme
        else:
            CustomUser.objects.filter(pk=request.user.pk).update(theme=theme)
        return Response({"theme": theme})
