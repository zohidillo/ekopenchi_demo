"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.urls import path, include, re_path
from django.views.generic import RedirectView
from django.views.static import serve

from django.conf import settings
from django.conf.urls.static import static
from config.drf_yasg import yasg_schema_view
from src.apps.core.views.health import healthz
import src.apps.public.views as public_views

# production moves the admin to a private path (ADMIN_URL in .env.prod)
ADMIN_URL = getattr(settings, "ADMIN_URL", "admin/").strip("/") + "/"

demo_mode = getattr(settings, "ERP_DEMO", False)
urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("", include("src.api.include_routers")),
]
if demo_mode:
    from config.demo_schema import schema as yasg_schema_view

    handler403 = "src.apps.core.demo.demo_forbidden"
    handler404 = "src.apps.core.demo.demo_not_found"
    handler500 = "src.apps.core.demo.demo_unavailable"
    urlpatterns += [path("", include("src.apps.core.demo_urls"))]
else:
    urlpatterns += [
        path(ADMIN_URL, admin.site.urls),
        path("api-auth/", include("rest_framework.urls")),
    ]

# Swagger/ReDoc: on in development, off in production unless ENABLE_API_DOCS=True
if getattr(settings, "ENABLE_API_DOCS", True):
    swagger = yasg_schema_view.with_ui("swagger", cache_timeout=0)
    if demo_mode:
        # ReDoc's supported package loads its own remote artwork; serve the local Swagger UI in the demo.
        docs_view = login_not_required(RedirectView.as_view(pattern_name="schema-swagger-ui"))
    else:
        docs_view = yasg_schema_view.with_ui("redoc", cache_timeout=0)
    urlpatterns += [
        path("docs/", docs_view, name="schema-redoc"),
        path("swagger/", login_not_required(swagger) if demo_mode else swagger, name="schema-swagger-ui"),
    ]

if settings.DEBUG and "debug_toolbar" in settings.INSTALLED_APPS:
    from debug_toolbar.toolbar import debug_toolbar_urls

    urlpatterns += debug_toolbar_urls()

# media (waybill PDFs) is served in every mode; the login middleware protects it (it is not exempt)
if demo_mode:
    from src.apps.core.demo import demo_waybill_media

    urlpatterns += [re_path(r"^media/docs/waybill-(?P<pk>[0-9]+)-(?P<language>ru|uz)\.pdf$", demo_waybill_media)]
else:
    urlpatterns += [
        re_path(rf"^{settings.MEDIA_URL.strip('/')}/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
# work photos of the public site: public on this host too (the CRM shows them), cached for a year
if not demo_mode:
    urlpatterns += [
        re_path(rf"^{settings.PUBLIC_MEDIA_URL.strip('/')}/(?P<path>.*)$", public_views.public_media),
    ]
urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
