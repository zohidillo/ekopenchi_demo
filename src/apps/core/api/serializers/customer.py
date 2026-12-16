from rest_framework import serializers

import src.core.models as models


def customer_debt(instance):
    """The "debt" annotation of CustomerListAPIView (no extra query), else the model property."""
    debt = getattr(instance, "debt", None)
    return instance.get_total_debt if debt is None else debt


class CustomerSerializer(serializers.ModelSerializer):
    get_total_debt = serializers.SerializerMethodField()

    class Meta:
        model = models.Customer
        fields = ("id", "get_full_name", "get_total_debt", "phone_number")
        ref_name = "CoreCustomer"

    def get_get_total_debt(self, instance):
        return customer_debt(instance)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = f"{instance.get_full_name} | {data['get_total_debt']}"
        return data


class CustomerDebtPaymentSerializer(serializers.Serializer):
    customer = serializers.IntegerField()
    debt = serializers.DecimalField(max_digits=16, decimal_places=2)
