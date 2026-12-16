from django.urls import path

import src.apps.core.api.view.telegram as view

urlpatterns = [
    path("status/", view.TelegramStatusAPIView.as_view(), name="telegram-status"),
]
