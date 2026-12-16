from src.mobile_api.views.base import *
from src.mobile_api.swagger import MobileProductsAutoSchema
from rest_framework.filters import SearchFilter
from django_filters.rest_framework import DjangoFilterBackend


class ProductCategoryViewSet(BaseViewSet):
    swagger_schema = MobileProductsAutoSchema
    queryset = models.ProductCategory.objects.select_related("created_by", "modified_by").all()
    serializer_class = serializers.ProductCategorySerializer
    filter_backends = [SearchFilter]
    search_fields = ["name"]  # ?search=non


class ProductMeasurementViewSet(BaseViewSet):
    swagger_schema = MobileProductsAutoSchema
    queryset = models.ProductMeasurement.objects.select_related("created_by", "modified_by").all()
    serializer_class = serializers.ProductMeasurementSerializer
    filter_backends = [SearchFilter]
    search_fields = ["name"]  # ?search=kg


class ProductViewSet(BaseViewSet):
    swagger_schema = MobileProductsAutoSchema
    queryset = models.Product.objects.select_related("category", "measurement", "created_by", "modified_by").prefetch_related("warehouse")
    serializer_class = serializers.ProductSerializer
    filter_backends = [SearchFilter, DjangoFilterBackend]
    search_fields = ["name"]  # ?search=guruch
    filterset_fields = ["category"]  # ?from rest_framework.views import APIView


from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status


class ProductCreateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = serializers.ProductCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        warehouse = serializer.save()

        return Response({
            "id": warehouse.id,
            "product_name": warehouse.product.name,
            "category": warehouse.category.name,
            "sell_price": warehouse.sell_price,
            "quantity": warehouse.quantity,
        }, status=status.HTTP_201_CREATED)

# gory=3

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status


class ProductUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request):
        serializer = serializers.ProductUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        warehouse = serializer.update(None, serializer.validated_data)

        return Response({
            "id": warehouse.id,
            "product_name": warehouse.product.name,
            "category": warehouse.product.category.name if warehouse.product.category else None,
            "measurement": warehouse.product.measurement.name if warehouse.product.measurement else None,
            "sell_price": warehouse.sell_price,  # o‘zgarmaydi
        }, status=status.HTTP_200_OK)