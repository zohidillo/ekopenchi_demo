from django.contrib.auth import get_user_model
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer


User = get_user_model()


class MobileUserSerializer(serializers.ModelSerializer):
    has_app_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "first_name",
            "last_name",
            "theme",
            "has_app_password",
        )
        read_only_fields = (
            "id",
            "username",
            "first_name",
            "last_name",
            "has_app_password",
        )

    def get_has_app_password(self, obj):
        return bool(getattr(obj, "password_2", None))


class MobileLoginRequestSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField()


class MobileLoginResponseSerializer(serializers.Serializer):
    refresh = serializers.CharField()
    access = serializers.CharField()
    user = MobileUserSerializer()


class MobileRefreshRequestSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class MobileRefreshResponseSerializer(serializers.Serializer):
    access = serializers.CharField()


class MobileTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = MobileUserSerializer(self.user).data
        return data


class MobileAppPasswordSetRequestSerializer(serializers.Serializer):
    password_2 = serializers.CharField()


class MobileAppPasswordVerifyRequestSerializer(serializers.Serializer):
    password_2 = serializers.CharField()


class MobileAppPasswordVerifyResponseSerializer(serializers.Serializer):
    valid = serializers.BooleanField()
    has_app_password = serializers.BooleanField()


class MobileAppPasswordResetRequestSerializer(serializers.Serializer):
    password = serializers.CharField()
    new_password_2 = serializers.CharField()

