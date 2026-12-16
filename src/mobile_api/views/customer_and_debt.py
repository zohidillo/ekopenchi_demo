from src.mobile_api.views.base import *
from rest_framework.filters import SearchFilter
from src.mobile_api.swagger import MobileCustomersAutoSchema


class CustomerViewSet(BaseViewSet):
    swagger_schema = MobileCustomersAutoSchema
    queryset = models.Customer.objects.select_related("created_by", "modified_by").all()
    serializer_class = serializers.CustomerSerializer
    search_fields = [
        "^first_name",
        "^last_name",
        "phone_number",
    ]
    filter_backends = [SearchFilter]
