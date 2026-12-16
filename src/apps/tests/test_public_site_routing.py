"""Host routing: the public site (PUBLIC_SITE_HOSTS) and the CRM are one project, separated by host name."""
import os
import shutil
import subprocess
import sys
import tempfile

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from src.apps.tests.base import WebFixtureTestCase

PUBLIC = "sayt.localhost"
CRM = "testserver"
# independent of the machine's .env.dev (the client sets PUBLIC_SITE_HOSTS=ekopenchi.uz there)
PUBLIC_HOST_SETTINGS = {"PUBLIC_SITE_HOSTS": [PUBLIC], "ALLOWED_HOSTS": [CRM, PUBLIC, f".{PUBLIC}"]}


class PublicMediaTestMixin:
    """A temporary PUBLIC_MEDIA_ROOT for the test, deleted afterwards."""

    def setUp(self):
        super().setUp()
        self.public_media_root = tempfile.mkdtemp(prefix="public_media_test_")
        override = override_settings(PUBLIC_MEDIA_ROOT=self.public_media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.public_media_root, ignore_errors=True)


@override_settings(**PUBLIC_HOST_SETTINGS)
class PublicSiteRoutingTests(PublicMediaTestMixin, WebFixtureTestCase):
    def get(self, path, host=CRM):
        return self.client.get(path, HTTP_HOST=host)

    def test_public_host_serves_home_without_login(self):
        self.client.logout()
        response = self.get("/", PUBLIC)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "public/home.html")
        self.assertTrue(response.wsgi_request.is_public_site)

    def test_crm_routes_are_404_on_public_host(self):
        for logged_in in (False, True):
            if logged_in:
                self.client.force_login(self.user)
            else:
                self.client.logout()
            for path in ("/home", "/customers/list", "/admin/", "/admin/login/", "/settings/telegram",
                         "/api/customers/", "/swagger/", "/site/works/", "/logout"):
                with self.subTest(path=path, logged_in=logged_in):
                    self.assertEqual(self.get(path, PUBLIC).status_code, 404)

    def test_healthz_answers_on_both_hosts(self):
        self.client.logout()
        for host in (PUBLIC, CRM):
            response = self.get("/healthz", host)
            self.assertEqual((response.status_code, response.content), (200, b"ok"))

    def test_crm_host_behaves_as_before(self):
        self.client.logout()
        response = self.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "auth/login.html")
        self.assertFalse(response.wsgi_request.is_public_site)
        response = self.get("/home")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/?next=/home")

    def test_www_and_port_and_case_work_like_the_public_host(self):
        self.client.logout()
        for host in (f"www.{PUBLIC}", f"{PUBLIC}:8088", f"WWW.{PUBLIC.upper()}:8088"):
            with self.subTest(host=host):
                response = self.get("/", host)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "public/home.html")
                self.assertEqual(self.get("/home", host).status_code, 404)

    def test_waybill_media_needs_login_and_is_not_on_public_host(self):
        folder = os.path.join(settings.MEDIA_ROOT, "docs")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "_routing_check.pdf")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("waybill")
        self.addCleanup(os.remove, path)
        url = "/media/docs/_routing_check.pdf"

        self.client.logout()
        response = self.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], f"/?next={url}")
        # the public URLconf has no /media/ route at all: a waybill can never be read through the public host
        self.assertEqual(self.get(url, PUBLIC).status_code, 404)

        self.client.force_login(self.user)
        self.assertEqual(self.get(url).status_code, 200)
        self.assertEqual(self.get(url, PUBLIC).status_code, 404)

    def test_public_media_is_open_and_cached_on_both_hosts(self):
        os.makedirs(os.path.join(self.public_media_root, "works"))
        with open(os.path.join(self.public_media_root, "works", "photo.webp"), "wb") as handle:
            handle.write(b"RIFF....WEBP")
        self.client.logout()
        for host in (PUBLIC, CRM, f"www.{PUBLIC}"):
            with self.subTest(host=host):
                response = self.get("/public-media/works/photo.webp", host)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Cache-Control"], "public, max-age=31536000, immutable")
                self.assertEqual(b"".join(response.streaming_content), b"RIFF....WEBP")
                self.assertEqual(self.get("/public-media/works/missing.webp", host).status_code, 404)
                # a path outside PUBLIC_MEDIA_ROOT is refused (SuspiciousFileOperation -> 400)
                self.assertIn(self.get("/public-media/../.env.dev", host).status_code, (400, 404))

    @override_settings(DEBUG=False)
    def test_public_404_page_is_public_styled_crm_keeps_default(self):
        response = self.get("/no-such-page", PUBLIC)
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "public/404.html")
        self.client.force_login(self.user)
        response = self.get("/no-such-page")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateNotUsed(response, "public/404.html")


DEBUG_TOOLBAR_URLS = """
import django
django.setup()
from django.urls import reverse
print(reverse("djdt:render_panel", urlconf="config.urls_public"))
"""


class DevelopmentDebugToolbarTests(SimpleTestCase):
    def test_public_urlconf_has_the_toolbar_urls_with_debug(self):
        """DEBUG=True (a developer machine) adds the debug toolbar to every page, the public host's too: without
        its URLs in config/urls_public.py every public page failed with "'djdt' is not a registered namespace"."""
        env = {k: v for k, v in os.environ.items() if k != "DJANGO_SETTINGS_MODULE"}
        env.update(DJANGO_SETTINGS_MODULE="config.settings.development", DEBUG="True")
        result = subprocess.run([sys.executable, "-c", DEBUG_TOOLBAR_URLS], cwd=settings.BASE_DIR, env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertTrue(result.stdout.strip().startswith("/__debug__/"), result.stdout)
