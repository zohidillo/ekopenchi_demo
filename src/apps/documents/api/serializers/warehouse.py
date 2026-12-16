from rest_framework import serializers

import src.documents.models as document_models
import src.core.models as core_models

from src.apps.documents.api.serializers.base import build_relational_model_serializer as base_ser


class WarehouseProductListSerializer(serializers.ModelSerializer):
    product = base_ser(core_models.Product, fields_=("id", "name",), ref_name_="WarehouseProductName")
    category = base_ser(core_models.ProductCategory, fields_=("id", "name",), ref_name_="WarehouseCategoryName")
    total_sell_price = serializers.DecimalField(
        max_digits=20,
        decimal_places=2,
        source="get_total_sell_price",
        read_only=True,
    )

    class Meta:
        model = document_models.Warehouse
        fields = ("id", "product", "category", "quantity", "sell_price", "total_sell_price")


class WarehouseSellPriceUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = document_models.Warehouse
        fields = ("sell_price",)

    def validate_sell_price(self, value):
        if value <= 0:
            raise serializers.ValidationError("sell_price must be greater than 0.")
        return value

    def update(self, instance, validated_data):
        sell_price = validated_data["sell_price"]
        document_models.Warehouse.objects.filter(pk=instance.pk).update(sell_price=sell_price)
        instance.sell_price = sell_price
        return instance

