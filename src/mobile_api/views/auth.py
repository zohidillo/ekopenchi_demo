from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from drf_yasg.utils import swagger_auto_schema
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from src.mobile_api.serializers.auth import (
    MobileAppPasswordResetRequestSerializer,
    MobileAppPasswordSetRequestSerializer,
    MobileAppPasswordVerifyRequestSerializer,
    MobileAppPasswordVerifyResponseSerializer,
    MobileLoginRequestSerializer,
    MobileLoginResponseSerializer,
    MobileRefreshRequestSerializer,
    MobileRefreshResponseSerializer,
    MobileTokenObtainPairSerializer,
    MobileUserSerializer,
)


class MobileTokenObtainPairView(TokenObtainPairView):
    permission_classes = [permissions.AllowAny]
    serializer_class = MobileTokenObtainPairSerializer

    @swagger_auto_schema(
        tags=["Mobile Auth"],
        operation_summary="Mobile login",
        request_body=MobileLoginRequestSerializer,
        responses={200: MobileLoginResponseSerializer},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class MobileTokenRefreshView(TokenRefreshView):
    permission_classes = [permissions.AllowAny]

    @swagger_auto_schema(
        tags=["Mobile Auth"],
        operation_summary="Refresh access token",
        request_body=MobileRefreshRequestSerializer,
        responses={200: MobileRefreshResponseSerializer},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class MobileMeView(generics.RetrieveUpdateAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = MobileUserSerializer
    http_method_names = ["get", "patch", "head", "options"]

    @swagger_auto_schema(tags=["Mobile Auth"], operation_summary="Get/update current user")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @swagger_auto_schema(tags=["Mobile Auth"], operation_summary="Update theme")
    def patch(self, request, *args, **kwargs):
        return super().patch(request, *args, **kwargs)

    def get_object(self):
        return self.request.user


class MobileAppPasswordSetView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Auth"],
        operation_summary="Set/update app lock password",
        request_body=MobileAppPasswordSetRequestSerializer,
        responses={200: MobileUserSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = MobileAppPasswordSetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        request.user.password_2 = make_password(serializer.validated_data["password_2"])
        request.user.save(update_fields=["password_2"])
        return Response(MobileUserSerializer(request.user).data, status=status.HTTP_200_OK)


class MobileAppPasswordVerifyView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Auth"],
        operation_summary="Verify app lock password",
        request_body=MobileAppPasswordVerifyRequestSerializer,
        responses={200: MobileAppPasswordVerifyResponseSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = MobileAppPasswordVerifyRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        raw = serializer.validated_data["password_2"]
        encoded = request.user.password_2 or ""
        has_app_password = bool(encoded)

        is_valid = False
        if has_app_password:
            is_valid = check_password(raw, encoded)
            if not is_valid:
                # Backward compatibility: if old plaintext values exist, accept once and upgrade to a hash.
                try:
                    identify_hasher(encoded)
                except ValueError:
                    if raw == encoded:
                        is_valid = True
                        request.user.password_2 = make_password(raw)
                        request.user.save(update_fields=["password_2"])

        return Response(
            {"valid": is_valid, "has_app_password": has_app_password},
            status=status.HTTP_200_OK,
        )


class MobileAppPasswordResetView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @swagger_auto_schema(
        tags=["Mobile Auth"],
        operation_summary="Reset app lock password using account password",
        request_body=MobileAppPasswordResetRequestSerializer,
        responses={200: MobileUserSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = MobileAppPasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if not request.user.check_password(serializer.validated_data["password"]):
            return Response(
                {"detail": "Invalid password."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        request.user.password_2 = make_password(serializer.validated_data["new_password_2"])
        request.user.save(update_fields=["password_2"])
        return Response(MobileUserSerializer(request.user).data, status=status.HTTP_200_OK)

