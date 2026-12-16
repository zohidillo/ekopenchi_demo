from src.mobile_api.serializers.base import *


class CustomerSerializer(BaseSerializer):
    class Meta:
        model = models.Customer
        fields = "__all__"
