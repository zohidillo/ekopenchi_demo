from django.urls import path

from src.mobile_api.debts import views

urlpatterns = [
    path("", views.MobileDebtListAPIView.as_view(), name="mobile_debt_list"),
    path("<int:customer_id>/", views.MobileDebtDetailAPIView.as_view(), name="mobile_debt_detail"),
    path(
        "<int:customer_id>/payments/",
        views.MobileDebtPaymentListAPIView.as_view(),
        name="mobile_debt_payments",
    ),
    path(
        "<int:customer_id>/adjustments/",
        views.MobileDebtAdjustmentListAPIView.as_view(),
        name="mobile_debt_adjustments",
    ),
    path("pay/", views.MobileDebtPaymentCreateAPIView.as_view(), name="mobile_debt_pay"),
    path("pay/<int:payment_id>/", views.MobileDebtPaymentDeleteAPIView.as_view(), name="mobile_debt_pay_delete"),
    path("adjust/", views.MobileDebtAdjustmentCreateAPIView.as_view(), name="mobile_debt_adjust"),
]
