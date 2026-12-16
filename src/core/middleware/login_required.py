from django.conf import settings
from django.contrib.auth.middleware import LoginRequiredMiddleware


class ProjectLoginRequiredMiddleware(LoginRequiredMiddleware):
    """Web pages and media (waybill PDFs) need a session login. /api/ is protected by DRF itself.
    The public site (PublicSiteMiddleware: request.is_public_site) has no login at all, and PUBLIC_MEDIA_URL (work
    photos of the public site) is public on every host."""

    def get_exempt_prefixes(self):
        return (
            "/api/",
            "/" + getattr(settings, "ADMIN_URL", "admin/").strip("/") + "/",
            settings.STATIC_URL if settings.STATIC_URL.startswith("/") else f"/{settings.STATIC_URL}",
            "/__debug__/",
            settings.PUBLIC_MEDIA_URL,
        )

    def process_view(self, request, view_func, view_args, view_kwargs):
        if getattr(request, "is_public_site", False):
            return None
        if request.path.startswith(self.get_exempt_prefixes()):
            return None
        return super().process_view(request, view_func, view_args, view_kwargs)
