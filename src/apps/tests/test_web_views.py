import re
import unittest

from django.conf import settings
from django.urls import URLResolver, get_resolver

from src.apps.tests.base import WebFixtureTestCase

LOGIN_URL = "/"

# Not part of the web interface: they have their own auth (DRF, admin) or only serve files.
SKIPPED_PREFIXES = ("admin/", "api/", "api-auth/", "__debug__/", "^__debug__/", "^static/", "^media/",
                    "^public-media/")

# Login page of the web interface and the container health check.
PUBLIC_ROUTES = {"login", "healthz"}

# Expected status of a logged-in GET when it is not a plain 200.
EXPECTED_STATUS = {
    "login": 302,  # a logged-in user is sent to the dashboard
    "logout": 302,
    "warehouse-update": 405,  # JSON endpoint of the warehouse list, POST only
    "manual-debt-delete": 405,  # POST only
    "customer-telegram": 405,  # link / unlink / test of the customer page, POST only
    "site-work-delete": 405,  # Sayt -> Ishlar: POST only
    "site-work-toggle": 405,
    "site-work-photo": 405,
    "calc-component-delete": 405,  # Sayt -> Kalkulyator: POST only
    "calc-template-delete": 405,
    "calc-estimate": 405,
    "site-lead-status": 405,  # Sayt -> Arizalar: POST only
    "site-lead-note": 405,
    "site-lead-customer": 405,
    "site-lead-resend": 405,
    "site-lead-delete": 405,
}


def iter_routes(patterns=None, prefix=""):
    for pattern in patterns if patterns is not None else get_resolver().url_patterns:
        if isinstance(pattern, URLResolver):
            yield from iter_routes(pattern.url_patterns, prefix + str(pattern.pattern))
        else:
            yield prefix + str(pattern.pattern), pattern.name


def web_routes():
    return [(route, name) for route, name in iter_routes() if not route.startswith(SKIPPED_PREFIXES)]


class WebRoutesSmokeTests(WebFixtureTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        import src.core.models as core_models

        cls.site_work = core_models.SiteWork.objects.create(title="Ish")
        cls.calc_component = core_models.CalcComponent.objects.get(name="Rom profili")  # data migration defaults
        cls.calc_template = core_models.CalcTemplate.objects.get(name="Eshik 1 tabaqali")
        cls.site_lead = core_models.SiteLead.objects.create(
            source="calculator", name="Ali", phone="+998901112233", ip_hash="x", construction=cls.calc_template.structure)
        recipient = core_models.TelegramRecipient.objects.create(name="Usta", chat_id=424242, receives_site_leads=True)
        cls.site_lead_delivery = core_models.SiteLeadDelivery.objects.create(lead=cls.site_lead, recipient=recipient)

    def pk_for(self, name):
        objects = {
            "product-update": self.product1,
            "category-update": self.category,
            "measurement-update": self.measurement,
            "customer-payment-update": self.customer_payment,
            "organization-payment-update": self.organization_payment,
            "customer-detail": self.customer,
            "customer-update": self.customer,
            "warehouse-update": self.warehouse1,
            "doc_purchase_update": self.purchase,
            "doc_purchase_return_update": self.purchase_return,
            "order-update": self.pending_order,
            "waybill-test": self.completed_order,
            "order-return-update": self.order_return,
            "manual-debt-delete": self.manual_debt,
            "customer-telegram": self.customer,
            "customer-telegram-notifications": self.customer,
            "site-work-update": self.site_work,
            "site-work-delete": self.site_work,
            "site-work-toggle": self.site_work,
            "site-work-photo": self.site_work,  # any id: a GET is refused before the lookup
            "calc-component-update": self.calc_component,
            "calc-component-delete": self.calc_component,
            "calc-template-update": self.calc_template,
            "calc-template-delete": self.calc_template,
            "site-lead-detail": self.site_lead,
            "site-lead-status": self.site_lead,
            "site-lead-note": self.site_lead,
            "site-lead-customer": self.site_lead,
            "site-lead-resend": self.site_lead,
            "site-lead-delete": self.site_lead,
            "site-lead-drawing": self.site_lead,
        }
        self.assertIn(name, objects, f"Route '{name}' needs a pk: add its fixture object to pk_for().")
        return objects[name].pk

    def build_url(self, route, name):
        if "<" in route:
            route = re.sub(r"<int:pk>", str(self.pk_for(name)), route)
            route = route.replace("<int:delivery_pk>", str(self.site_lead_delivery.pk))
        self.assertNotIn("<", route, f"Unsupported URL parameter in route '{route}'.")
        return "/" + route

    def test_route_list_is_not_empty(self):
        self.assertGreater(len(web_routes()), 30)

    def test_anonymous_web_redirects_to_login(self):
        self.client.logout()
        for route, name in web_routes():
            url = self.build_url(route, name)
            with self.subTest(url=url):
                response = self.client.get(url)
                if name in PUBLIC_ROUTES:
                    self.assertEqual(response.status_code, 200, f"{url} must be public")
                else:
                    self.assertEqual(response.status_code, 302, f"{url} is open to anonymous users")
                    self.assertEqual(response.headers["Location"], f"{LOGIN_URL}?next={url}")

    def test_logged_in_get_works_for_every_route(self):
        for route, name in web_routes():
            url = self.build_url(route, name)
            with self.subTest(url=url):
                self.client.force_login(self.user)
                response = self.client.get(url)
                self.assertEqual(
                    response.status_code, EXPECTED_STATUS.get(name, 200), f"{url} returned {response.status_code}")
                if response.status_code == 302 and name != "logout":
                    self.assertFalse(
                        response.headers["Location"].startswith(f"{LOGIN_URL}?next="),
                        f"{url} sent a logged-in user back to the login page",
                    )

    def test_completed_documents_open_read_only(self):
        for url in (
            f"/document/sales/update/{self.completed_order.pk}",
            f"/document/purchase/update/{self.purchase.pk}",
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'type="submit"')
                self.assertNotContains(response, 'id="add-more"')

    def test_pending_order_form_has_save_and_add_row_buttons(self):
        response = self.client.get(f"/document/sales/update/{self.pending_order.pk}")
        self.assertContains(response, 'type="submit"')
        self.assertContains(response, 'id="add-more"')

    def test_dashboard_shows_customer_and_product_names(self):
        response = self.client.get("/home")

        self.assertContains(response, self.customer.get_full_name)
        self.assertContains(response, self.product1.name)
        self.assertContains(response, self.completed_order.waybill_number)

    def test_unknown_pk_returns_404(self):
        for url in (
            "/document/sales/update/999999",
            "/document/sales/test/waybill/999999",
            "/document/sales-return/update/999999",
            "/document/purchase/update/999999",
            "/document/purchase-return/update/999999",
            "/payments/customer/update/999999",
            "/payments/organization/update/999999",
            "/customers/999999",
            "/product/update/999999",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_swagger_and_redoc_need_web_login(self):
        self.client.logout()
        for url in ("/swagger/", "/docs/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], f"{LOGIN_URL}?next={url}")


class ApiPermissionTests(WebFixtureTestCase):
    def test_api_anonymous_is_rejected(self):
        self.client.logout()
        for url in (
            "/api/customer/list/",
            "/api/sales/list/",
            "/api/products/category/list/",
            "/api/warehouse/",
        ):
            with self.subTest(url=url):
                # 401, not a redirect: the login middleware must leave /api/ to DRF
                self.assertEqual(self.client.get(url).status_code, 401)

    def test_api_works_with_web_session(self):
        response = self.client.get("/api/customer/list/")
        self.assertEqual(response.status_code, 200)

    @unittest.skipIf(settings.MOBILE_API_ENABLED, "Mobil API MOBILE_API_ENABLED=True bilan yoqilgan")
    def test_mobile_api_is_closed_by_default(self):
        self.client.logout()
        response = self.client.post(
            "/api/mobile/auth/login/", {"username": "web_admin", "password": "pass12345"},
            content_type="application/json")
        self.assertEqual(response.status_code, 404)
        for url in ("/api/mobile/dashboard/", "/api/mobile/orders/", "/api/mobile/debts/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/api/mobile/dashboard/").status_code, 404)

    @unittest.skipUnless(settings.MOBILE_API_ENABLED, "Mobil API o'chirilgan (MOBILE_API_ENABLED=False)")
    def test_mobile_login_and_refresh_are_public(self):
        self.client.logout()
        login = self.client.post(
            "/api/mobile/auth/login/", {"username": "web_admin", "password": "pass12345"},
            content_type="application/json")
        self.assertEqual(login.status_code, 200)
        refresh = self.client.post(
            "/api/mobile/auth/refresh/", {"refresh": login.json()["refresh"]}, content_type="application/json")
        self.assertEqual(refresh.status_code, 200)

        me = self.client.get("/api/mobile/auth/me/", HTTP_AUTHORIZATION=f"Bearer {login.json()['access']}")
        self.assertEqual(me.status_code, 200)
