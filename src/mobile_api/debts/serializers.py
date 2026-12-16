from decimal import Decimal

from django.conf import settings

from rest_framework import serializers

import src.core.models as core_models
import src.documents.models as doc_models
from src.mobile_api.debts.models import CustomerDebtPayment, DebtAdjustment


class MobileDebtCustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = core_models.Customer
        fields = ("id", "first_name", "last_name", "phone_number")


class MobileDebtListItemSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField()
    full_name = serializers.CharField()
    total_debt = serializers.DecimalField(max_digits=15, decimal_places=2)


class MobileDebtListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    total_all_debts = serializers.DecimalField(max_digits=15, decimal_places=2)
    results = MobileDebtListItemSerializer(many=True)


class MobileDebtOrderSerializer(serializers.ModelSerializer):
    order_id = serializers.IntegerField(source="id")
    total_amount = serializers.DecimalField(source="total_sum", max_digits=15, decimal_places=2)
    created_at = serializers.DateTimeField(source="added_at")

    class Meta:
        model = doc_models.DocOrder
        fields = ("order_id", "debt_amount", "total_amount", "created_at")

    def to_representation(self, instance):
        result = super().to_representation(instance)
        if getattr(settings, "ERP_DEMO", False):
            result["debt_amount"] = self.fields["debt_amount"].to_representation(instance.remaining_balance)
        return result


class MobileDebtDetailSerializer(serializers.Serializer):
    customer = MobileDebtCustomerSerializer()
    total_debt = serializers.DecimalField(max_digits=15, decimal_places=2)
    orders = MobileDebtOrderSerializer(many=True)


class MobileDebtPaymentCreateSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=15, decimal_places=2)

    def validate_amount(self, value: Decimal):
        if value <= 0:
            raise serializers.ValidationError("amount must be greater than 0.")
        return value


class MobileDebtPaymentListItemSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = CustomerDebtPayment
        fields = ("id", "amount", "created_at", "created_by")

    def get_created_by(self, obj):
        return obj.created_by.username if obj.created_by else ""


class MobileDebtPaymentListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    total_paid = serializers.DecimalField(max_digits=15, decimal_places=2)
    results = MobileDebtPaymentListItemSerializer(many=True)


class MobileDebtAdjustmentCreateSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=15, decimal_places=2)
    comment = serializers.CharField()

    def validate_amount(self, value: Decimal):
        if value == 0:
            raise serializers.ValidationError("amount cannot be 0.")
        return value

    def validate_comment(self, value: str):
        if not value.strip():
            raise serializers.ValidationError("comment is required.")
        return value


class MobileDebtAdjustmentListItemSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = DebtAdjustment
        fields = ("amount", "comment", "created_at", "created_by")

    def get_created_by(self, obj):
        return obj.created_by.username if obj.created_by else ""


class MobileDebtAdjustmentListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = MobileDebtAdjustmentListItemSerializer(many=True)
