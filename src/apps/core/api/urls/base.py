from django.urls import path, include

from src.apps.core.api.view.settings import ThemeAPIView

urlpatterns = [
    path("products/", include("src.apps.core.api.urls.product")),
    path("customer/", include("src.apps.core.api.urls.customer")),
    path("telegram/", include("src.apps.core.api.urls.telegram")),
    path("settings/theme/", ThemeAPIView.as_view(), name="api-settings-theme"),
]
