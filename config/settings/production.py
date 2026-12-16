"""Production settings for one internet-facing VPS behind Caddy (HTTPS terminates in Caddy).

Everything secret or host-specific comes from .env.prod (git-ignored); see .env.prod.example.
Local development keeps using config.settings.development unchanged.
"""
import os

from django.core.exceptions import ImproperlyConfigured

# development.py reads DEBUG and ALLOWED_HOSTS as required variables; production sets them itself,
# so they are not needed in .env.prod. DEBUG=False here also keeps debug_toolbar out.
os.environ["DEBUG"] = "False"
os.environ.setdefault("ALLOWED_HOSTS", "")

from .development import *  # noqa: E402,F401,F403

DEBUG = False

SECRET_KEY = env("SECRET_KEY")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("SECRET_KEY must be at least 50 characters long in production.")

SITE_DOMAIN = env("SITE_DOMAIN")
# the public site (src/apps/public/, picked by host in PublicSiteMiddleware): ekopenchi.uz next to crm.ekopenchi.uz
PUBLIC_DOMAIN = env("PUBLIC_DOMAIN", default="").strip()
if not PUBLIC_DOMAIN:
    raise ImproperlyConfigured("PUBLIC_DOMAIN is missing in .env.prod (the public site's domain, e.g. firma.uz).")
if PUBLIC_DOMAIN.lower() == SITE_DOMAIN.lower():
    raise ImproperlyConfigured("PUBLIC_DOMAIN must differ from SITE_DOMAIN (the CRM would become unreachable).")
PUBLIC_SITE_HOSTS = [host.lower() for host in env.list("PUBLIC_SITE_HOSTS", default=[PUBLIC_DOMAIN])]
PUBLIC_SITE_URL = env("PUBLIC_SITE_URL", default=f"https://{PUBLIC_DOMAIN}").rstrip("/")
CRM_SITE_URL = env("CRM_SITE_URL", default=f"https://{SITE_DOMAIN}").rstrip("/")
# work photos in the public_media_data volume: web and bot write, Caddy serves /public-media/ from it read-only
PUBLIC_MEDIA_ROOT = env("PUBLIC_MEDIA_ROOT", default="/var/www/ekopen-erp/public_media")

ALLOWED_HOSTS = [SITE_DOMAIN, f"www.{SITE_DOMAIN}"] + env.list("EXTRA_ALLOWED_HOSTS", default=[])
ALLOWED_HOSTS += [name for host in PUBLIC_SITE_HOSTS for name in (host, f"www.{host}") if name not in ALLOWED_HOSTS]
CSRF_TRUSTED_ORIGINS = [f"https://{host}" for host in ALLOWED_HOSTS]

# Caddy terminates TLS and tells Django the original scheme and host.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
SECURE_SSL_REDIRECT = True
# the container healthcheck calls gunicorn over plain http
SECURE_REDIRECT_EXEMPT = [r"^healthz/?$"]

SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
CSRF_COOKIE_SECURE = True

# 0 on the first day; raised to 31536000 once HTTPS is confirmed working (docs/VPS_DEPLOY.md, section 10).
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# media lives in the media_data volume shared by web and bot
MEDIA_ROOT = env("MEDIA_ROOT", default="/var/www/ekopen-erp/media")

ADMIN_URL = env("ADMIN_URL", default="admin/")

# Swagger/ReDoc and the DRF browsable API are developer tools; JSON only on the server.
ENABLE_API_DOCS = env.bool("ENABLE_API_DOCS", default=False)
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

# Caddy is the one proxy in front of gunicorn: the client IP is the right-most X-Forwarded-For entry.
CLIENT_IP_PROXY_COUNT = env.int("CLIENT_IP_PROXY_COUNT", default=1)

# stdout only (docker logs); warnings and errors, no SQL, no request bodies.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {
        "stdout": {"class": "logging.StreamHandler", "stream": "ext://sys.stdout", "formatter": "plain"},
    },
    "root": {"handlers": ["stdout"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": ["stdout"], "level": "WARNING", "propagate": False},
        "django.security": {"handlers": ["stdout"], "level": "WARNING", "propagate": False},
        "django.db.backends": {"handlers": ["stdout"], "level": "WARNING", "propagate": False},
    },
}
