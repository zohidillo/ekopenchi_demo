from src.mobile_api.serializers.base import *
from django.conf import settings


class ProductCategorySerializer(BaseSerializer):
    class Meta:
        model = models.ProductCategory
        fields = '__all__'


class ProductMeasurementSerializer(BaseSerializer):
    class Meta:
        model = models.ProductMeasurement
        fields = '__all__'


class ProductSerializer(BaseSerializer):
    price = serializers.SerializerMethodField()

    class Meta:
        model = models.Product
        fields = '__all__'

    def get_price(self, obj):
        warehouse = obj.warehouse.first()  # related_name='warehouse'
        if warehouse:
            return warehouse.sell_price
        return 0

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["category"] = ProductCategorySerializer(instance.category).data
        data["measurement"] = ProductMeasurementSerializer(instance.measurement).data
        if getattr(settings, "ERP_DEMO", False):
            warehouse = instance.warehouse.first()
            data["warehouse_id"] = warehouse.pk if warehouse else None
            data["quantity"] = warehouse.quantity if warehouse else 0
        return data


from rest_framework import serializers
from src.core.models import Product, ProductCategory, ProductMeasurement
from src.documents.models import Warehouse


class ProductCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    category_id = serializers.IntegerField()
    measurement_id = serializers.IntegerField()
    sell_price = serializers.DecimalField(max_digits=15, decimal_places=2)

    def validate(self, attrs):
        # category tekshir
        try:
            attrs["category"] = ProductCategory.objects.get(id=attrs["category_id"])
        except ProductCategory.DoesNotExist:
            raise serializers.ValidationError({"category_id": "Category not found"})

        # measurement tekshir
        try:
            attrs["measurement"] = ProductMeasurement.objects.get(id=attrs["measurement_id"])
        except ProductMeasurement.DoesNotExist:
            raise serializers.ValidationError({"measurement_id": "Measurement not found"})

        return attrs

    def create(self, validated_data):
        # 1. Product yaratish
        product = Product.objects.create(
            name=validated_data["name"],
            category=validated_data["category"],
            measurement=validated_data["measurement"],
        )

        # 2. Warehouse yaratish
        warehouse = Warehouse.objects.create(
            product=product,
            category=validated_data["category"],
            sell_price=validated_data["sell_price"],
            quantity=2,  # default
        )

        return warehouse

from rest_framework import serializers
from src.core.models import Product, ProductCategory, ProductMeasurement
from src.documents.models import Warehouse


class ProductUpdateSerializer(serializers.Serializer):
    warehouse_id = serializers.IntegerField()
    name = serializers.CharField(max_length=255)
    category_id = serializers.IntegerField()
    measurement_id = serializers.IntegerField()

    def validate(self, attrs):
        # warehouse
        try:
            attrs["warehouse"] = Warehouse.objects.get(id=attrs["warehouse_id"])
        except Warehouse.DoesNotExist:
            raise serializers.ValidationError({"warehouse_id": "Warehouse not found"})

        # category
        try:
            attrs["category"] = ProductCategory.objects.get(id=attrs["category_id"])
        except ProductCategory.DoesNotExist:
            raise serializers.ValidationError({"category_id": "Category not found"})

        # measurement
        try:
            attrs["measurement"] = ProductMeasurement.objects.get(id=attrs["measurement_id"])
        except ProductMeasurement.DoesNotExist:
            raise serializers.ValidationError({"measurement_id": "Measurement not found"})

        return attrs

    def update(self, instance, validated_data):
        warehouse = validated_data["warehouse"]
        product = warehouse.product

        # 🔥 faqat product update
        product.name = validated_data["name"]
        product.category = validated_data["category"]
        product.measurement = validated_data["measurement"]
        product.save()

        return warehouse