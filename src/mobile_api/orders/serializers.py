from decimal import Decimal

from rest_framework import serializers

import src.core.models as core_models
import src.documents.models as doc_models
from src.core.models.contants import CONSTANTS


class DocOrderAddedBySerializer(serializers.ModelSerializer):
    class Meta:
        model = core_models.CustomUser
        fields = ("id", "username", "first_name", "last_name")


class MobileOrderItemInSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=15, decimal_places=2)

    def validate_quantity(self, value: Decimal):
        if value <= 0:
            raise serializers.ValidationError("quantity must be greater than 0.")
        return value


class MobileOrderUpsertSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField()
    items = MobileOrderItemInSerializer(many=True)
    paid_amount = serializers.DecimalField(max_digits=15, decimal_places=2)

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError("items cannot be empty.")
        product_ids = [item["product_id"] for item in value]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError("Bu mahsulot shu hujjatda allaqachon tanlangan.")
        return value

    def validate_paid_amount(self, value: Decimal):
        if value < 0:
            raise serializers.ValidationError("paid_amount must be 0 or greater.")
        return value


class MobileCustomerSerializer(serializers.ModelSerializer):
    total_debt = serializers.SerializerMethodField()

    def get_total_debt(self, obj):
        debt = getattr(obj, 'debts', None)
        if not debt:
            return 0
        first = obj.debts.all().first()
        return first.total_debt if first else 0

    class Meta:
        model = core_models.Customer
        fields = ("id", "first_name", "last_name", "phone_number", "total_debt")


class MobileOrderItemOutSerializer(serializers.ModelSerializer):
    warehouse_id = serializers.IntegerField(source="product.id")
    product_id = serializers.IntegerField(source="product.product.id")
    product_name = serializers.CharField(source="product.product.name", default="")

    category_id = serializers.IntegerField(source="category.id", allow_null=True)
    category_name = serializers.CharField(source="category.name", default="")

    quantity = serializers.DecimalField(max_digits=15, decimal_places=2)
    price = serializers.DecimalField(source="sale_price", max_digits=15, decimal_places=2)
    sum = serializers.DecimalField(source="sale_sum", max_digits=15, decimal_places=2)

    def get_product_name(self, obj):
        if obj.product and obj.product.product:
            return obj.product.product.name
        return ""

    def get_category_name(self, obj):
        if obj.category:
            return obj.category.name
        return ""

    class Meta:
        model = doc_models.DocOrderItem
        fields = (
            "id",
            "product_id",
            "warehouse_id",
            "product_name",
            "category_id",
            "category_name",
            "quantity",
            "price",
            "sum",
        )


class MobileOrderListSerializer(serializers.ModelSerializer):
    customer = MobileCustomerSerializer()
    total_amount = serializers.DecimalField(source="total_sum", max_digits=15, decimal_places=2)
    debt_amount = serializers.DecimalField(max_digits=15, decimal_places=2)
    created_by = DocOrderAddedBySerializer()

    waybill_number = serializers.CharField()
    payment_status = serializers.CharField(source="get_payment_status")
    status = serializers.CharField(source="get_status")

    class Meta:
        model = doc_models.DocOrder
        fields = (
            "id",
            "customer",
            "total_amount",
            "paid_amount",
            "debt_amount",
            "added_at",
            "created_by",
            "waybill_number",
            "payment_status",
            "status",
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["added_at"] = instance.added_at.strftime("%Y-%m-%d %H:%M")
        return data


class MobileOrderDetailSerializer(MobileOrderListSerializer):
    items = MobileOrderItemOutSerializer(many=True)
    waybill_path = serializers.CharField()

    class Meta(MobileOrderListSerializer.Meta):
        fields = MobileOrderListSerializer.Meta.fields + ("items", "waybill_path")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["added_at"] = instance.added_at.strftime("%Y-%m-%d %H:%M")
        return data


class MobileOrderListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = MobileOrderListSerializer(many=True)


class MobileOrderChangeStatusSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=CONSTANTS.DOC_ORDER_STATUS.CHOICES)

    def validate_status(self, value):
        if value == "pending":
            raise serializers.ValidationError("Pendingga qaytarib bo‘lmaydi")
        return value
