from django.urls import path

from src.apps.documents.api.views.warehouse import WarehouseListAPIView, WarehouseSellPriceUpdateAPIView

urlpatterns = [
    path("", WarehouseListAPIView.as_view(), name="warehouse-list"),
    path("<int:pk>/price/", WarehouseSellPriceUpdateAPIView.as_view(), name="warehouse-price-update"),
]

