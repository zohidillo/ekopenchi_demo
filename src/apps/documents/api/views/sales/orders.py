from django.db.models import DecimalField, ExpressionWrapper, F
from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

import src.documents.models as models
import src.apps.documents.api.serializers as serializers
from src.services.doc_order_service import DocOrderService


class DocOrderViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    queryset = models.DocOrder.objects.select_related("customer", "created_by", "modified_by")
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.action == "list":
            return serializers.SaleSerializer
        if self.action == "retrieve":
            return serializers.GetDocOrderSerializer
        if self.action == "create":
            return serializers.PostDocOrderSerializer
        return serializers.GetDocOrderSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action != "list":
            return qs

        customer = self.request.query_params.get("customer")
        if not customer:
            return qs

        return (
            qs.filter(customer=customer)
            .annotate(
                remaining_balances=ExpressionWrapper(
                    F("total_sum") - F("paid_amount"),
                    output_field=DecimalField(),
                )
            )
            .filter(remaining_balances__gt=0)
        )

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        order = self.get_object()
        DocOrderService.complete_order(order)
        return Response({"status": "completed"})

