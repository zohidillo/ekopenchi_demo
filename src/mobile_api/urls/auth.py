from django.urls import path

import src.mobile_api.views.auth as views

urlpatterns = [
    path("login/", views.MobileTokenObtainPairView.as_view(), name="mobile_auth_login"),
    path("refresh/", views.MobileTokenRefreshView.as_view(), name="mobile_auth_refresh"),
    path("me/", views.MobileMeView.as_view(), name="mobile_auth_me"),
    path("app-password/", views.MobileAppPasswordSetView.as_view(), name="mobile_auth_app_password_set"),
    path(
        "app-password/verify/",
        views.MobileAppPasswordVerifyView.as_view(),
        name="mobile_auth_app_password_verify",
    ),
    path(
        "app-password/reset/",
        views.MobileAppPasswordResetView.as_view(),
        name="mobile_auth_app_password_reset",
    ),
]

