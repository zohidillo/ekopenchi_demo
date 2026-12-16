from rest_framework.routers import DefaultRouter
from django.urls import path

from src.mobile_api.orders.views import MobileOrderViewSet, MobileOrderChangeStatusAPIView

router = DefaultRouter()
router.register("", MobileOrderViewSet, basename="mobile_orders")

urlpatterns = [
              path("change-status/", MobileOrderChangeStatusAPIView.as_view(), name="mobile_orders"),
          ] + router.urls
