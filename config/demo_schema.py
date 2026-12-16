from django.urls import include, path
from drf_yasg import openapi
from drf_yasg.views import get_schema_view
from rest_framework.permissions import AllowAny


schema = get_schema_view(
    openapi.Info(
        title="Ekopen ERP · Mobile API",
        default_version="v1",
        description="JWT API for the isolated Ekopen ERP portfolio demo.",
    ),
    public=True,
    permission_classes=(AllowAny,),
    authentication_classes=(),
    patterns=[path("api/mobile/", include("src.mobile_api.main_routers"))],
)
