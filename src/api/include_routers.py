from django.conf import settings
from django.urls import path, include

urlpatterns = [
    path("", include("src.apps.core.urls.auth")),
    path("product/", include("src.apps.core.urls.products")),
    path("payments/", include("src.apps.core.urls.payments")),
    path("customers/", include("src.apps.core.urls.customer")),

    path("document/warehouse/", include("src.apps.documents.urls.warehouse")),
    path("document/purchase/", include("src.apps.documents.urls.doc_purchase")),
    path("document/purchase-return/", include("src.apps.documents.urls.doc_purchase_return")),

    path("document/sales/", include("src.apps.documents.urls.order")),
    path("document/sales-return/", include("src.apps.documents.urls.order_return")),

    path("reports/", include("src.apps.documents.urls.reports")),
]

if not getattr(settings, "ERP_DEMO", False):
    urlpatterns += [
        path("settings/", include("src.apps.core.urls.settings")),
        path("site/", include("src.apps.core.urls.site")),
    ]

url_apis = [
    path("api/", include("src.apps.core.api.urls.base")),
    path("api/", include("src.apps.documents.api.urls.base")),
]

if settings.MOBILE_API_ENABLED:
    url_apis.append(path("api/mobile/", include("src.mobile_api.main_routers")))

urlpatterns += url_apis
