from config.settings.base import *

from datetime import timedelta

_demo_settings = os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings.demo"
SECRET_KEY = "" if _demo_settings else env("SECRET_KEY")
DEBUG = False if _demo_settings else env.bool("DEBUG")

ALLOWED_HOSTS = [] if _demo_settings else str(env("ALLOWED_HOSTS")).split(",")
# the public site's hosts and their www. form (PUBLIC_SITE_HOSTS in base.py)
ALLOWED_HOSTS += [name for host in PUBLIC_SITE_HOSTS for name in (host, f"www.{host}") if name not in ALLOWED_HOSTS]

EXTERNAL_APPS = ["rest_framework", "django.contrib.humanize", "drf_yasg", "django_filters", "axes"]
LOCAL_APPS = ["src.core", "src.documents"]
LOCAL_APPS += ["src.mobile_api"]
# Mobile routes are off unless MOBILE_API_ENABLED=True in .env.dev; the app, tables and migrations stay.
MOBILE_API_ENABLED = env.bool("MOBILE_API_ENABLED", default=False)

INSTALLED_APPS += EXTERNAL_APPS + LOCAL_APPS

# django-debug-toolbar only on a developer machine (DEBUG=True): never in the client's containers,
# where it would add a query panel and SQL capture to every page.
if DEBUG:
    INSTALLED_APPS += ["debug_toolbar"]
    MIDDLEWARE.insert(
        MIDDLEWARE.index("django.middleware.csrf.CsrfViewMiddleware") + 1,
        "debug_toolbar.middleware.DebugToolbarMiddleware",
    )
    INTERNAL_IPS = ["127.0.0.1"]

AUTH_USER_MODEL = "core.CustomUser"
LOGIN_URL = "login"

# django-axes: 5 wrong passwords for the same username from the same IP lock that pair for 15 minutes.
# Axes watches every authenticate(request, ...) call: the web login, the admin, DRF Basic auth and JWT.
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
MIDDLEWARE += ["axes.middleware.AxesMiddleware"]  # last, as the axes docs require
AXES_ENABLED = env.bool("AXES_ENABLED", default=True)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_CALLABLE = "src.apps.core.views.auth.lockout.lockout_response"
AXES_CLIENT_IP_CALLABLE = "src.core.client_ip.client_ip"
# number of reverse proxies in front of Django: 0 on the laptop (no proxy), 1 behind Caddy (production.py)
CLIENT_IP_PROXY_COUNT = env.int("CLIENT_IP_PROXY_COUNT", default=0)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "" if _demo_settings else env("DB_NAME"),
        "USER": "" if _demo_settings else env("DB_USER"),
        "PASSWORD": "" if _demo_settings else env("DB_PASSWORD"),
        "HOST": "" if _demo_settings else env("DB_HOST"),
        "PORT": 5432,
        # keep one connection per worker thread open for a minute instead of reconnecting on every request
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

# Production (DEBUG=False): only warnings and errors reach the container log; no SQL logging.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO" if DEBUG else "WARNING", "propagate": False},
        "django.db.backends": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}

TIME_ZONE = "Asia/Tashkent"

MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, "media")

STATIC_URL = 'static/'
STATIC_ROOT = os.path.join(BASE_DIR, "asserts")
STATICFILES_DIRS = [
    os.path.join(BASE_DIR, "static")
]

# message
from django.contrib.messages import constants as messages

MESSAGE_TAGS = {
    messages.DEBUG: 'alert-secondary',
    messages.INFO: 'alert-info',
    messages.SUCCESS: 'alert-success',
    messages.WARNING: 'alert-warning',
    messages.ERROR: 'alert-danger',
}

REST_FRAMEWORK = {
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated'
    ],
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.BasicAuthentication',
    ),
    'COERCE_DECIMAL_TO_STRING': False,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
    ],
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=1),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "AUTH_HEADER_TYPES": ("Bearer",),
}

SWAGGER_SETTINGS = {
    'SECURITY_DEFINITIONS': {
        'Bearer': {
            'type': 'apiKey',
            'name': 'Authorization',
            'in': 'header',
            'description': 'JWT Authorization header. Example: "Bearer <access_token>"',
        }
    }
}

# INTERNAL_IPS = [
#     "127.0.0.1",
# ]

# Telegram daily report, sent by the bot process (python manage.py run_telegram_bot, docker service "bot").
# DAILY_REPORT_TIME is local time (TIME_ZONE); days missed while the laptop was off or offline are sent later,
# but only the last DAILY_REPORT_CATCHUP_DAYS days.
DAILY_REPORT_TIME = env("DAILY_REPORT_TIME", default="23:00")
DAILY_REPORT_CATCHUP_DAYS = env.int("DAILY_REPORT_CATCHUP_DAYS", default=7)
