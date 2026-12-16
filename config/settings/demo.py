"""Isolated portfolio configuration. Only DEMO_* inputs configure this deployment."""

from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .development import *


ERP_DEMO = True
DEBUG = False
SECRET_KEY = env("DEMO_SECRET_KEY")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("DEMO_SECRET_KEY must contain at least 50 characters.")

ALLOWED_HOSTS = env.list("DEMO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
if "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("List specific demo hosts.")
PUBLIC_SITE_HOSTS = []
PUBLIC_SITE_URL = ""
MOBILE_API_ENABLED = True
ENABLE_API_DOCS = True
DEMO_READ_ONLY = env.bool("DEMO_READ_ONLY", default=True)

DEMO_DB_NAME = "ekopen_portfolio_demo"
DEMO_DB_USER = "ekopen_portfolio_demo"
DEMO_DB_MARKER = "ekopen:portfolio:isolated:v1"
demo_db_host = env("DEMO_DB_HOST", default="erp-demo-db")
if demo_db_host != "erp-demo-db" and not Path(demo_db_host).is_absolute():
    raise ImproperlyConfigured("The demo requires its Compose database or an explicitly provisioned local Unix socket.")
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": DEMO_DB_NAME,
        "USER": DEMO_DB_USER,
        "PASSWORD": env("DEMO_DB_PASSWORD", default=""),
        "HOST": demo_db_host,
        "PORT": "5432",
        "TEST": {"NAME": "test_ekopen_portfolio_demo"},
    }
}

demo_storage = Path(env("DEMO_STORAGE", default="/var/lib/ekopen-demo"))
if not demo_storage.is_absolute() or demo_storage.resolve() in {BASE_DIR, Path("/"), Path("/var/www/ekopen-erp")}:
    raise ImproperlyConfigured("DEMO_STORAGE must be an absolute, dedicated directory.")
if Path("/var/www/ekopen-erp") in demo_storage.resolve().parents:
    raise ImproperlyConfigured("Production storage is unavailable to the demo.")
MEDIA_ROOT = demo_storage / "media"
PUBLIC_MEDIA_ROOT = demo_storage / "unused-public"
STATIC_ROOT = demo_storage / "static"
STATIC_URL = "/static/"

LANGUAGE_CODE = "ru"
LANGUAGES = [("ru", "Русский"), ("uz", "O‘zbekcha")]
LOCALE_PATHS = [BASE_DIR / "locale"]
LANGUAGE_COOKIE_NAME = "ekopen_demo_language"
LANGUAGE_COOKIE_SAMESITE = "Lax"

MIDDLEWARE.remove("src.core.middleware.public_site.PublicSiteMiddleware")
MIDDLEWARE.insert(MIDDLEWARE.index("django.middleware.common.CommonMiddleware"),
                  "src.apps.core.demo.DemoLocaleMiddleware")
MIDDLEWARE.insert(MIDDLEWARE.index("src.core.middleware.login_required.ProjectLoginRequiredMiddleware"),
                  "src.apps.core.demo.DemoAccessMiddleware")
TEMPLATES[0]["OPTIONS"]["context_processors"].append("src.apps.core.demo.demo_context")

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "src.core.demo_auth.DemoModelBackend",
]
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "src.core.demo_auth.DemoJWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_CLASSES": ["src.core.demo_auth.DemoRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"demo": "360/minute"},
}
SIMPLE_JWT = {
    **SIMPLE_JWT,
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=8),
    "USER_AUTHENTICATION_RULE": "src.core.demo_auth.allowed_demo_user",
}
AXES_ENABLED = True
# Compose ingress always appends its peer. DEMO_PROXY_COUNT counts proxies in front of ingress.
CLIENT_IP_PROXY_COUNT = env.int("DEMO_PROXY_COUNT", default=0) + int(env.bool("DEMO_INGRESS", default=False))
SESSION_COOKIE_NAME = "ekopen_demo_session"
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_NAME = "ekopen_demo_csrf"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "src.apps.core.demo.demo_csrf_failure"
CSRF_TRUSTED_ORIGINS = env.list("DEMO_CSRF_TRUSTED_ORIGINS", default=[])
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = LANGUAGE_COOKIE_SECURE = env.bool("DEMO_HTTPS", default=False)
SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
if SESSION_COOKIE_SECURE:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 86400
SWAGGER_SETTINGS = {**SWAGGER_SETTINGS, "USE_SESSION_AUTH": False, "DOC_EXPANSION": "list"}
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
