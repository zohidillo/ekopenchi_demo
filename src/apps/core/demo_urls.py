from django.contrib.auth.decorators import login_not_required
from django.urls import path
from django.views.i18n import JavaScriptCatalog

from src.apps.core import demo


urlpatterns = [
    path("demo/login/", demo.demo_login, name="demo-login"),
    path("profil/", demo.profile, name="demo-profile"),
    path("i18n/setlang/", demo.demo_language, name="set_language"),
    path("i18n/javascript/", login_not_required(JavaScriptCatalog.as_view()), name="javascript-catalog"),
]
