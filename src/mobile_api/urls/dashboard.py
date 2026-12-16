from django.urls import path
from src.mobile_api.views.dashboard import DashboardAPIView

urlpatterns = [
    path("dashboard/", DashboardAPIView.as_view()),
]
