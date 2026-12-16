import datetime

from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

import src.documents.models as doc_models
from src.mobile_api.pagination import MobilePagination
from src.mobile_api.orders.serializers import (
    MobileOrderDetailSerializer,
    MobileOrderListSerializer,
    MobileOrderListResponseSerializer,
    MobileOrderUpsertSerializer,
)
from src.mobile_api.orders.services import MobileOrderItemInput, MobileOrderService
from src.mobile_api.swagger import MobileOrdersAutoSchema


class MobileOrderViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated]
    swagger_schema = MobileOrdersAutoSchema
    http_method_names = ["get", "post", "put", "delete", "head", "options"]
    pagination_class = MobilePagination

    queryset = (
        doc_models.DocOrder.objects.select_related("customer")
        .prefetch_related("items__product__product")
        .all()
    )

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action != "list":
            return qs

        customer_id = self.request.query_params.get("customer_id")
        if customer_id:
            qs = qs.filter(customer_id=customer_id)

        date_str = self.request.query_params.get("date")
        if date_str:
            try:
                date_value = datetime.date.fromisoformat(date_str)
            except ValueError as e:
                raise ValidationError({"date": [f"Invalid date format: {e}. Expected YYYY-MM-DD."]})
            qs = qs.filter(added_at__date=date_value)

        return qs

    def get_serializer_class(self):
        if self.action in {"create", "update"}:
            return MobileOrderUpsertSerializer
        if self.action == "retrieve":
            return MobileOrderDetailSerializer
        return MobileOrderListSerializer

    @swagger_auto_schema(
        operation_summary="List orders",
        manual_parameters=[
            openapi.Parameter("customer_id", openapi.IN_QUERY, type=openapi.TYPE_INTEGER, required=False),
            openapi.Parameter("date", openapi.IN_QUERY, type=openapi.TYPE_STRING, required=False,
                              description="YYYY-MM-DD"),
        ],
        responses={200: MobileOrderListResponseSerializer},
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @swagger_auto_schema(
        operation_summary="Get order detail",
        responses={200: MobileOrderDetailSerializer},
    )
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)

    @swagger_auto_schema(
        operation_summary="Create order",
        request_body=MobileOrderUpsertSerializer,
        responses={201: MobileOrderDetailSerializer},
    )
    def create(self, request, *args, **kwargs):
        serializer = MobileOrderUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        items = [
            MobileOrderItemInput(
                product_id=i["product_id"],
                quantity=i["quantity"],
            )
            for i in serializer.validated_data["items"]
        ]
        order = MobileOrderService.create_order(
            user=request.user,
            customer_id=serializer.validated_data["customer_id"],
            items=items,
            paid_amount=serializer.validated_data["paid_amount"],
        )

        order = self.queryset.get(pk=order.pk)
        return Response(MobileOrderDetailSerializer(order).data, status=status.HTTP_201_CREATED)

    @swagger_auto_schema(
        operation_summary="Replace order (items are fully replaced)",
        request_body=MobileOrderUpsertSerializer,
        responses={200: MobileOrderDetailSerializer},
    )
    def update(self, request, *args, **kwargs):
        serializer = MobileOrderUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        items = [
            MobileOrderItemInput(
                product_id=i["product_id"],
                quantity=i["quantity"],
            )
            for i in serializer.validated_data["items"]
        ]

        order = MobileOrderService.update_order(
            user=request.user,
            order_id=int(kwargs["pk"]),
            customer_id=serializer.validated_data["customer_id"],
            items=items,
            paid_amount=serializer.validated_data["paid_amount"],
        )

        order = self.queryset.get(pk=order.pk)
        return Response(MobileOrderDetailSerializer(order).data)

    @swagger_auto_schema(operation_summary="Delete order", responses={204: "No Content"})
    def destroy(self, request, *args, **kwargs):
        try:
            MobileOrderService.delete_order(order_id=int(kwargs["pk"]))
        except doc_models.DocOrder.DoesNotExist:
            raise NotFound("Order not found.")
        return Response(status=status.HTTP_204_NO_CONTENT)


from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from src.services.doc_order_service import DocOrderService
from .serializers import MobileOrderChangeStatusSerializer


class MobileOrderChangeStatusAPIView(APIView):

    def post(self, request):
        serializer = MobileOrderChangeStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        order_id = serializer.validated_data['order_id']
        new_status = serializer.validated_data['status']

        order = get_object_or_404(doc_models.DocOrder, id=order_id)

        # ❗ allaqachon completed bo‘lsa qayta ishlamaymiz
        if order.status == "completed":
            return Response({"detail": "Order allaqachon yakunlangan"}, status=400)

        # 🔥 AGAR COMPLETED BO‘LSA
        if new_status == "completed":
            if order.status == "completed":
                return Response({"detail": "Allaqachon yakunlangan"}, status=400)

            # Stock, payment history, customer debt and debt_amount are all handled by the service
            try:
                with transaction.atomic():
                    order.status = "completed"
                    order.save()
                    DocOrderService.complete_order(order)
            except DjangoValidationError as e:
                return Response({"detail": " ".join(e.messages)}, status=400)

        else:
            # boshqa statuslar uchun oddiy update
            order.status = new_status
            order.save()

        return Response({
            "success": True,
            "status": order.status
        })
