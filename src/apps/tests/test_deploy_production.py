"""VPS deploy: production settings, /healthz, admin path and API docs switch."""
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import clear_url_caches, resolve, Resolver404

BASE_DIR = Path(settings.BASE_DIR)
LONG_KEY = "k" * 64

PRINT_SETTINGS = """
import json, django
django.setup()
from django.conf import settings as s
print(json.dumps({
    "DEBUG": s.DEBUG,
    "SESSION_COOKIE_SECURE": s.SESSION_COOKIE_SECURE,
    "CSRF_COOKIE_SECURE": s.CSRF_COOKIE_SECURE,
    "SESSION_COOKIE_HTTPONLY": s.SESSION_COOKIE_HTTPONLY,
    "SECURE_SSL_REDIRECT": s.SECURE_SSL_REDIRECT,
    "ALLOWED_HOSTS": s.ALLOWED_HOSTS,
    "CSRF_TRUSTED_ORIGINS": s.CSRF_TRUSTED_ORIGINS,
    "SECURE_HSTS_SECONDS": s.SECURE_HSTS_SECONDS,
    "X_FRAME_OPTIONS": s.X_FRAME_OPTIONS,
    "ENABLE_API_DOCS": s.ENABLE_API_DOCS,
    "renderers": s.REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"],
    "debug_toolbar": "debug_toolbar" in s.INSTALLED_APPS,
    "PUBLIC_SITE_HOSTS": s.PUBLIC_SITE_HOSTS,
    "PUBLIC_SITE_URL": s.PUBLIC_SITE_URL,
    "PUBLIC_MEDIA_ROOT": s.PUBLIC_MEDIA_ROOT,
}))
"""


def run_production(secret_key, **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "DEBUG", "ALLOWED_HOSTS", "PUBLIC_"))}
    env.update({
        "DJANGO_SETTINGS_MODULE": "config.settings.production",
        "SECRET_KEY": secret_key,
        "SITE_DOMAIN": "crm.example.test",
        "PUBLIC_DOMAIN": "example.test",
        "DB_NAME": "unused", "DB_USER": "unused", "DB_PASSWORD": "unused", "DB_HOST": "localhost",
        **extra,
    })
    return subprocess.run([sys.executable, "-c", PRINT_SETTINGS], cwd=BASE_DIR, env=env,
                          capture_output=True, text=True, timeout=60)


class ProductionSettingsTests(SimpleTestCase):
    def test_production_settings_require_long_secret_key(self):
        result = run_production("short-key")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ImproperlyConfigured", result.stderr)
        self.assertIn("at least 50 characters", result.stderr)
        self.assertNotIn("short-key", result.stderr)

    def test_production_debug_is_false_and_cookies_secure(self):
        result = run_production(LONG_KEY, DEBUG="True", EXTRA_ALLOWED_HOSTS="10.0.0.5")
        self.assertEqual(result.returncode, 0, result.stderr)
        values = json.loads(result.stdout)
        self.assertIs(values["DEBUG"], False)
        self.assertIs(values["debug_toolbar"], False)
        self.assertIs(values["SESSION_COOKIE_SECURE"], True)
        self.assertIs(values["CSRF_COOKIE_SECURE"], True)
        self.assertIs(values["SESSION_COOKIE_HTTPONLY"], True)
        self.assertIs(values["SECURE_SSL_REDIRECT"], True)
        self.assertEqual(values["ALLOWED_HOSTS"], ["crm.example.test", "www.crm.example.test", "10.0.0.5",
                                                   "example.test", "www.example.test"])
        self.assertIn("https://crm.example.test", values["CSRF_TRUSTED_ORIGINS"])
        self.assertEqual(values["SECURE_HSTS_SECONDS"], 0)
        self.assertEqual(values["X_FRAME_OPTIONS"], "DENY")
        self.assertIs(values["ENABLE_API_DOCS"], False)
        self.assertEqual(values["renderers"], ["rest_framework.renderers.JSONRenderer"])


    def test_public_site_hosts_urls_and_media_in_production(self):
        values = json.loads(run_production(LONG_KEY).stdout)
        self.assertEqual(values["PUBLIC_SITE_HOSTS"], ["example.test"])
        self.assertEqual(values["PUBLIC_SITE_URL"], "https://example.test")
        self.assertEqual(values["PUBLIC_MEDIA_ROOT"], "/var/www/ekopen-erp/public_media")
        self.assertIn("https://www.example.test", values["CSRF_TRUSTED_ORIGINS"])

        values = json.loads(run_production(LONG_KEY, PUBLIC_SITE_HOSTS="example.test,example.uz",
                                           PUBLIC_SITE_URL="https://example.uz/").stdout)
        self.assertEqual(values["PUBLIC_SITE_URL"], "https://example.uz")
        self.assertIn("www.example.uz", values["ALLOWED_HOSTS"])

        for extra, message in (({"PUBLIC_DOMAIN": "crm.example.test"}, "must differ from SITE_DOMAIN"),
                               ({"PUBLIC_DOMAIN": ""}, "PUBLIC_DOMAIN")):
            result = run_production(LONG_KEY, **extra)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, result.stderr)

    def test_caddy_compose_and_env_example_serve_the_public_site(self):
        caddy = (BASE_DIR / "deploy" / "Caddyfile").read_text(encoding="utf-8")
        self.assertIn("{$PUBLIC_DOMAIN} {", caddy)
        self.assertIn("www.{$PUBLIC_DOMAIN} {", caddy)
        self.assertIn("redir https://{$PUBLIC_DOMAIN}{uri} permanent", caddy)
        public_block = caddy[caddy.index("\n{$PUBLIC_DOMAIN} {"):]
        self.assertIn("handle_path /public-media/*", public_block)
        self.assertIn("root * /srv/public_media", public_block)
        self.assertIn('header Cache-Control "public, max-age=31536000, immutable"', public_block)
        self.assertIn("reverse_proxy web:8088", public_block)
        self.assertNotIn("/media/", public_block.replace("/public-media/", ""))  # waybills never via Caddy
        compose = (BASE_DIR / "docker-compose.prod.yml").read_text(encoding="utf-8")
        self.assertIn("public_media_data:/srv/public_media:ro", compose)
        self.assertEqual(compose.count("public_media_data:/var/www/ekopen-erp/public_media"), 2)  # web and bot
        self.assertIn("PUBLIC_DOMAIN: ${PUBLIC_DOMAIN:?", compose)
        example = (BASE_DIR / ".env.prod.example").read_text(encoding="utf-8")
        for key in ("PUBLIC_DOMAIN=", "PUBLIC_SITE_HOSTS=", "PUBLIC_SITE_URL="):
            self.assertIn(f"\n{key}", example)


class HealthzTests(TestCase):
    def test_healthz_ok_without_login(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        self.assertEqual(self.client.head("/healthz").status_code, 200)

    @override_settings(SECURE_SSL_REDIRECT=True, SECURE_REDIRECT_EXEMPT=[r"^healthz/?$"])
    def test_healthz_is_not_redirected_to_https(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/login/").status_code, 301)

    def test_healthz_503_when_db_down(self):
        broken = mock.MagicMock()
        broken.cursor.side_effect = OperationalError("connection refused")
        with mock.patch("src.apps.core.views.health.connection", broken):
            response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"connection refused", response.content)


class UrlSwitchTests(SimpleTestCase):
    def reload_urls(self):
        import config.urls
        clear_url_caches()
        importlib.reload(config.urls)

    def tearDown(self):
        self.reload_urls()

    def test_admin_url_from_settings(self):
        with override_settings(ADMIN_URL="boshqaruv-test/"):
            self.reload_urls()
            self.assertEqual(resolve("/boshqaruv-test/").app_name, "admin")
            with self.assertRaises(Resolver404):
                resolve("/admin/")
            # the admin keeps its own login page instead of the site login redirect
            response = self.client.get("/boshqaruv-test/")
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response["Location"].startswith("/boshqaruv-test/login/"))

    def test_api_docs_disabled_when_flag_false(self):
        with override_settings(ENABLE_API_DOCS=False):
            self.reload_urls()
            for path in ("/docs/", "/swagger/"):
                with self.assertRaises(Resolver404):
                    resolve(path)
        self.reload_urls()
        self.assertEqual(resolve("/swagger/").url_name, "schema-swagger-ui")
