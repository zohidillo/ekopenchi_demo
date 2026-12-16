"""URLconf of the public site (PublicSiteMiddleware picks it by host): the public pages, robots.txt, sitemap.xml and
the work photos and /healthz (the same container check as the CRM host). No CRM route, no /admin/, no /api/, no /media/ (waybill PDFs stay on the CRM host behind the login)."""
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path, re_path

import src.apps.public.views as public_views
from src.apps.core.views.health import healthz

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("", include("src.apps.public.urls")),
    re_path(rf"^{settings.PUBLIC_MEDIA_URL.strip('/')}/(?P<path>.*)$", public_views.public_media),
]
urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

# a developer machine (DEBUG=True) renders the debug toolbar on this host too: its panel URLs must resolve here
if settings.DEBUG and "debug_toolbar" in settings.INSTALLED_APPS:
    from debug_toolbar.toolbar import debug_toolbar_urls

    urlpatterns += debug_toolbar_urls()

handler404 = "src.apps.public.views.page_not_found"
