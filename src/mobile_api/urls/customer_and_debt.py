from rest_framework.routers import DefaultRouter

import src.mobile_api.views.customer_and_debt as views

router = DefaultRouter()
router.register('customers', views.CustomerViewSet, basename='mobile-customer')

urlpatterns = router.urls
