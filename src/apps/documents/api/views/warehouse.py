from rest_framework import generics
from rest_framework.permissions import BasePermission, IsAuthenticated

import src.documents.models as document_models

from src.apps.documents.api.serializers.warehouse import (
    WarehouseProductListSerializer,
    WarehouseSellPriceUpdateSerializer,
)

from rest_framework.pagination import PageNumberPagination


class MobilePagination(PageNumberPagination):
    page_size = 15
    page_size_query_param = None


class IsWarehouseOwnerOrSuperuser(BasePermission):
    def has_object_permission(self, request, view, obj):
        return bool(request.user and (request.user.is_superuser or obj.created_by_id == request.user.id))


class WarehouseListAPIView(generics.ListAPIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = WarehouseProductListSerializer
    pagination_class = MobilePagination
    filterset_fields = ("category",)

    def get_queryset(self):
        return (
            document_models.Warehouse.objects.select_related("product", "category")
            .order_by("-added_at")
        )


class WarehouseSellPriceUpdateAPIView(generics.UpdateAPIView):
    permission_classes = (IsAuthenticated, IsWarehouseOwnerOrSuperuser)
    serializer_class = WarehouseSellPriceUpdateSerializer

    def get_queryset(self):
        return document_models.Warehouse.objects.select_related("product", "category")
