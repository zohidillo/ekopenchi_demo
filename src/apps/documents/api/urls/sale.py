from django.urls import path
from rest_framework.routers import DefaultRouter

import src.apps.documents.api.views.sales as view

router = DefaultRouter()
router.register("orders", view.DocOrderViewSet, basename="doc_orders")
router.register("list", view.DocOrderView)
router.register("create", view.CreateDocOrderAPIView, basename="doc_order_create")
router.register("detail", view.DetailDocOrderAPIView, basename="doc_order_detail")

urlpatterns = [
                  path("get-waybill/<int:id>", view.GetWaybillDocument.as_view(), name="get_waybill"),
                  path("send-waybill-telegram/<int:id>", view.SendWaybillTelegramAPIView.as_view(),
                       name="send_waybill_telegram"),
              ] + router.urls
