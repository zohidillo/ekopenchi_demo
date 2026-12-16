from django.conf import settings
from django.urls import path

import src.apps.documents.api.views.analytics as view

urlpatterns = [
    path("yearly_sale_data/", view.YearlySaleDataView.as_view()),
    path("monthly_sale_data/", view.MonthlySaleDataView.as_view())
]

if getattr(settings, "ERP_DEMO", False):
    from src.apps.documents.api.views.analytics.portfolio import PortfolioTrendAPIView

    urlpatterns += [path("trend/<str:period>/", PortfolioTrendAPIView.as_view())]
