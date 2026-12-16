from decimal import Decimal

from django.conf import settings
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from drf_yasg.utils import swagger_auto_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

import src.core.models as core_models
import src.documents.models as doc_models
from src.mobile_api.debts.models import CustomerDebtPayment, DebtAdjustment
from src.mobile_api.debts.serializers import (
    MobileDebtAdjustmentCreateSerializer,
    MobileDebtAdjustmentListItemSerializer,
    MobileDebtAdjustmentListResponseSerializer,
    MobileDebtDetailSerializer,
    MobileDebtListItemSerializer,
    MobileDebtListResponseSerializer,
    MobileDebtPaymentCreateSerializer,
    MobileDebtPaymentListItemSerializer,
    MobileDebtPaymentListResponseSerializer,
)
from src.mobile_api.pagination import MobilePagination
from src.mobile_api.debts.portfolio import PortfolioDebtService
from src.mobile_api.debts.services import MobileDebtService


class MobileDebtListAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Debts"],
        operation_summary="List customer debts",
        responses={200: MobileDebtListResponseSerializer},
    )
    def get(self, request):
        debts = (
            core_models.CustomerDebt.objects.select_related("customer")
            .filter(total_debt__gt=0)
            .order_by("-total_debt", "customer_id")
        )
        total_all_debts = debts.aggregate(total=Coalesce(Sum("total_debt"), Decimal("0.00"))).get("total") or Decimal("0.00")
        paginator = MobilePagination()
        page = paginator.paginate_queryset(debts, request, view=self)
        results = MobileDebtListItemSerializer(
            [
                {
                    "customer_id": debt.customer_id,
                    "full_name": debt.customer.get_full_name,
                    "total_debt": debt.total_debt,
                }
                for debt in page
            ],
            many=True,
        ).data
        response = paginator.get_paginated_response(results)
        response.data["total_all_debts"] = total_all_debts
        return response


class MobileDebtDetailAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Debts"],
        operation_summary="Get debt detail by customer",
        responses={200: MobileDebtDetailSerializer},
    )
    def get(self, request, customer_id: int):
        customer = get_object_or_404(core_models.Customer, pk=customer_id)
        customer_debt = core_models.CustomerDebt.objects.filter(customer_id=customer_id).first()
        total_debt = customer_debt.total_debt if customer_debt else 0

        orders = doc_models.DocOrder.objects.filter(customer_id=customer_id, is_completed=True).order_by("added_at", "id")
        if getattr(settings, "ERP_DEMO", False):
            orders = orders.filter(total_sum__gt=Coalesce("paid_amount", Decimal("0")))
        else:
            orders = orders.filter(debt_amount__gt=0)
        serializer = MobileDebtDetailSerializer(
            {
                "customer": customer,
                "total_debt": total_debt,
                "orders": orders,
            }
        )
        return Response(serializer.data)


class MobileDebtPaymentCreateAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Debts"],
        operation_summary="Create debt payment",
        request_body=MobileDebtPaymentCreateSerializer,
        responses={201: "Created"},
    )
    def post(self, request):
        serializer = MobileDebtPaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        service = PortfolioDebtService if getattr(settings, "ERP_DEMO", False) else MobileDebtService
        service.create_payment(
            customer_id=serializer.validated_data["customer_id"],
            amount=serializer.validated_data["amount"],
            user=request.user,
        )
        return Response({"message": "ok"}, status=status.HTTP_201_CREATED)


class MobileDebtPaymentListAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Debts"],
        operation_summary="List customer payments",
        responses={200: MobileDebtPaymentListResponseSerializer},
    )
    def get(self, request, customer_id: int):
        payment_qs = (
            CustomerDebtPayment.objects.select_related("created_by")
            .filter(customer_id=customer_id)
            .order_by("-id")
        )
        if getattr(settings, "ERP_DEMO", False):
            # The web ledger is the source of truth for the shared demo database.
            payment_qs = core_models.PaymentHistory.objects.filter(
                customer_id=customer_id, payment_type=core_models.CONSTANTS.PAYMENT_TYPE.payment,
                source=core_models.CONSTANTS.PAYMENT_SOURCE.manual,
            ).select_related("created_by").annotate(created_at=F("added_at")).order_by("-created_at", "-id")
        total_paid = payment_qs.aggregate(total=Coalesce(Sum("amount"), Decimal("0.00"))).get("total") or Decimal("0.00")
        paginator = MobilePagination()
        page = paginator.paginate_queryset(payment_qs, request, view=self)
        results = MobileDebtPaymentListItemSerializer(page, many=True).data
        response = paginator.get_paginated_response(results)
        response.data["total_paid"] = total_paid
        return response


class MobileDebtPaymentDeleteAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Debts"],
        operation_summary="Delete debt payment",
        responses={204: "No Content"},
    )
    def delete(self, request, payment_id: int):
        service = PortfolioDebtService if getattr(settings, "ERP_DEMO", False) else MobileDebtService
        service.delete_payment(payment_id=payment_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MobileDebtAdjustmentCreateAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Debts"],
        operation_summary="Create debt adjustment",
        request_body=MobileDebtAdjustmentCreateSerializer,
        responses={201: "Created"},
    )
    def post(self, request):
        serializer = MobileDebtAdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        service = PortfolioDebtService if getattr(settings, "ERP_DEMO", False) else MobileDebtService
        service.create_adjustment(
            customer_id=serializer.validated_data["customer_id"],
            amount=serializer.validated_data["amount"],
            comment=serializer.validated_data["comment"],
            user=request.user,
        )
        return Response({"message": "ok"}, status=status.HTTP_201_CREATED)


class MobileDebtAdjustmentListAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Debts"],
        operation_summary="List debt adjustments",
        responses={200: MobileDebtAdjustmentListResponseSerializer},
    )
    def get(self, request, customer_id: int):
        adjustments = (
            DebtAdjustment.objects.select_related("created_by")
            .filter(customer_id=customer_id)
            .order_by("-id")
        )
        paginator = MobilePagination()
        page = paginator.paginate_queryset(adjustments, request, view=self)
        serializer = MobileDebtAdjustmentListItemSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)
