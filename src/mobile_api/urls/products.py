from django.urls import path
from rest_framework.routers import DefaultRouter

import src.mobile_api.views.products as views

app_name = "mobile-products"

router = DefaultRouter()

router.register("products", views.ProductViewSet, basename="products")
router.register("category", views.ProductCategoryViewSet, basename="category")
router.register("measurement", views.ProductMeasurementViewSet, basename="measurement")

urlpatterns = [

                  path("warehouse/create/",
                       views.ProductCreateAPIView.as_view(), name="product-create"),
                  path("warehouse/update/", views.ProductUpdateAPIView.as_view(), name="product-update"),

              ] + router.urls
