from django.urls import path

import src.apps.core.views.settings as view

urlpatterns = [
    path("telegram", view.telegram_settings_view, name="telegram-settings"),
]
