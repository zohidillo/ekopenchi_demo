from django.urls import path, include

urlpatterns = [
    path("", include("src.mobile_api.urls.products")),
    path("", include("src.mobile_api.urls.dashboard")),
    path("", include("src.mobile_api.urls.customer_and_debt")),
    path("auth/", include("src.mobile_api.urls.auth")),
    path("orders/", include("src.mobile_api.orders.urls")),
    path("debts/", include("src.mobile_api.debts.urls")),
]
