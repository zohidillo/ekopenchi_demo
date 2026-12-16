import io
from datetime import date, timedelta
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import resolve, reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from src.core.demo_auth import DEMO_ROLES
from src.core.models import (
    CustomUser, Customer, CustomerDebt, CustomerNotification, PaymentHistory, ProductCategory, ProductMeasurement,
)
from src.documents.models import DocOrder, DocOrderReturn
from src.services.daily_summary import daily_summary, day_bounds
from src.services.demo_data import PASSWORDS
from src.services.telegram import check_telegram_token, get_telegram_bot_token, is_telegram_reachable, send_text
from src.services.telegram_bot.api import TelegramAPI


class SeedSafetyTests(SimpleTestCase):
    def test_seed_rejects_non_demo_settings_without_querying(self):
        with override_settings(SETTINGS_MODULE="config.settings.production", ERP_DEMO=False):
            with self.assertRaisesMessage(CommandError, "requires config.settings.demo"):
                call_command("seed_demo", reset=True)


@skipUnless(getattr(settings, "ERP_DEMO", False), "Requires config.settings.demo")
class DemoIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operator = CustomUser.objects.create_user(
            username="demo-operator", password=PASSWORDS["demo-operator"], role=DEMO_ROLES["demo-operator"]
        )
        cls.other_user = CustomUser.objects.create_superuser(username="unlisted", password="not-demo", email="")
        cls.customer = Customer.objects.create(first_name="Fictional")
        cls.sale = DocOrder.objects.create(customer=cls.customer, status="completed", is_completed=True)

    def login(self):
        response = self.client.post("/demo/login/", {"account": "demo-operator"})
        self.assertRedirects(response, "/home", fetch_redirect_response=False)

    def test_debug_and_routes(self):
        self.assertFalse(settings.DEBUG)
        self.login()
        for path in (
            "/admin/", "/site/settings/", "/site/leads/", "/site/works/", "/site/calculator/",
            "/kalkulyator/", "/ariza/", "/public-media/file.webp", "/api-auth/login/", "/settings/telegram",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        self.assertNotContains(self.client.get("/home"), "/site/calculator/")
        self.assertEqual(self.client.get("/profil/").status_code, 200)
        self.assertEqual(self.client.get("/media/docs/waybill-1-ru.pdf.key").status_code, 404)

    def test_default_russian_and_cookie_persists_in_web_and_js(self):
        response = self.client.get("/", HTTP_ACCEPT_LANGUAGE="uz")
        self.assertContains(response, "Вход в систему")
        self.assertContains(response, 'lang="ru"')
        self.assertContains(response, "/static/css/portfolio.css")
        self.assertEqual(response.headers["X-Ekopen-Edition"], "portfolio")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertIn("ekopen_demo_csrf", response.cookies)
        self.assertContains(self.client.get("/i18n/javascript/"), "gettext")
        self.assertEqual(self.client.get("/i18n/setlang/").status_code, 405)
        self.client.post("/i18n/setlang/", {"language": "uz", "next": "/"})
        self.assertContains(self.client.get("/"), "Tizimga kirish")
        self.login()
        home = self.client.get("/home")
        self.assertContains(home, 'lang="uz"')
        self.assertContains(home, "Hujjat raqami")
        self.assertContains(home, "Jami buyurtmalar")
        self.assertNotContains(home, "Номер документа")
        self.client.post("/i18n/setlang/", {"language": "ru", "next": "/home"})
        home = self.client.get("/home")
        self.assertContains(home, "Продажи за сегодня")
        self.assertContains(home, "Номер документа")

    def test_demo_login_csrf_and_account_allowlist(self):
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post("/demo/login/", {"account": "demo-operator"}).status_code, 403)
        self.client.post("/demo/login/", {"account": "unlisted"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.post("/", {"username": "unlisted", "password": "not-demo"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.login()
        self.assertEqual(self.client.session["_auth_user_id"], str(self.operator.pk))
        self.assertFalse(self.operator.is_superuser)

    @override_settings(DEMO_READ_ONLY=True)
    def test_readonly_and_mock_telegram(self):
        self.login()
        self.assertEqual(self.client.post("/product/create", {}).status_code, 403)
        self.assertEqual(self.client.post("/api/mobile/auth/app-password/", {"password_2": "1234"}).status_code, 403)
        self.assertEqual(
            self.client.post("/api/mobile/auth/app-password/reset/", {"new_password_2": "1234"}).status_code, 403,
        )
        for method, path in (
            ("post", "/api/mobile/debts/pay/"),
            ("post", "/api/mobile/debts/adjust/"),
            ("delete", "/api/mobile/debts/pay/1/"),
        ):
            self.assertEqual(getattr(self.client, method)(path).status_code, 403)
        with self.assertLogs("ekopen.demo.telegram", "WARNING") as recorded:
            response = self.client.post(f"/api/sales/send-waybill-telegram/{self.sale.pk}")
        self.assertTrue(response.json()["simulated"])
        self.assertIn(f"order={self.sale.pk}", recorded.output[0])
        self.assertFalse(CustomerNotification.objects.exists())

    def test_telegram_transports_never_make_network_requests(self):
        session = Mock()
        with patch("src.services.telegram.requests.get") as get, patch("src.services.telegram.requests.post") as post:
            self.assertEqual(get_telegram_bot_token(), "")
            self.assertFalse(check_telegram_token("invalid")[0])
            self.assertFalse(is_telegram_reachable())
            self.assertFalse(send_text(1, "test")[0])
            self.assertFalse(TelegramAPI(session=session, token_getter=lambda: "ignored").send_message(1, "test").ok)
            get.assert_not_called()
            post.assert_not_called()
            self.assertEqual(session.mock_calls, [])
        with self.assertRaisesMessage(CommandError, "cannot run in demo settings"):
            call_command("run_telegram_bot", once=True)

    def test_mobile_jwt_and_schema(self):
        api = APIClient()
        self.assertEqual(api.get("/api/mobile/dashboard/").status_code, 401)
        login = api.post("/api/mobile/auth/login/", {
            "username": "demo-operator",
            "password": PASSWORDS["demo-operator"],
        }, format="json")
        self.assertEqual(login.status_code, 200, login.content)
        refresh = api.post("/api/mobile/auth/refresh/", {"refresh": login.json()["refresh"]}, format="json")
        self.assertEqual(refresh.status_code, 200)
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.json()['access']}")
        for path in ("dashboard/", "auth/me/", "products/", "customers/", "orders/", "debts/"):
            with self.subTest(path=path):
                self.assertEqual(api.get("/api/mobile/" + path).status_code, 200)
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.other_user).access_token}")
        self.assertEqual(api.get("/api/mobile/auth/me/").status_code, 401)
        self.assertRedirects(self.client.get("/docs/"), "/swagger/", fetch_redirect_response=False)
        schema = api.get("/swagger/?format=openapi", HTTP_ACCEPT="application/openapi+json")
        self.assertEqual(schema.status_code, 200)
        schema_body = schema.json()
        self.assertEqual(schema_body["basePath"], "/api/mobile")
        self.assertNotIn("contact", schema_body["info"])

    @override_settings(DEMO_READ_ONLY=False)
    def test_mobile_debt_reads_web_ledger(self):
        PaymentHistory.objects.create(
            customer=self.customer, amount=Decimal("14000"), source="manual",
            payment_type="payment", created_by=self.operator,
        )
        self.login()
        response = self.client.get(f"/api/mobile/debts/{self.customer.pk}/payments/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total_paid"], 14000)
        self.assertEqual(response.json()["results"][0]["created_by"], self.operator.username)
        self.assertEqual(self.client.post("/api/mobile/debts/pay/", {}).status_code, 400)

    @override_settings(DEMO_READ_ONLY=False)
    def test_catalog_redirects_to_crm_with_mobile_routes_enabled(self):
        self.login()
        for entity, model in (("category", ProductCategory), ("measurement", ProductMeasurement)):
            with self.subTest(entity=entity):
                name = f"{entity}-list"
                crm = f"/product/{entity}/list"
                mobile = f"/api/mobile/{entity}/"
                self.assertEqual(reverse(name), crm)
                self.assertEqual(reverse(f"mobile-products:{name}"), mobile)
                self.assertEqual(resolve(crm).view_name, name)
                self.assertEqual(resolve(mobile).view_name, f"mobile-products:{name}")
                self.assertRedirects(self.client.post(reverse(f"{entity}-create"), {"name": "Created"}), crm)
                obj = model.objects.get(name="Created")
                self.assertRedirects(self.client.post(
                    reverse(f"{entity}-update", args=[obj.pk]), {"name": "Renamed"},
                ), crm)
                obj.refresh_from_db()
                self.assertEqual(obj.name, "Renamed")
                self.assertEqual(self.client.get(mobile).status_code, 200)
        self.assertEqual(reverse("product-create"), "/product/create")
        self.assertEqual(reverse("mobile-products:product-create"), "/api/mobile/warehouse/create/")
        root = self.client.get("/api/mobile/").json()
        self.assertEqual(root["category"], "http://testserver/api/mobile/category/")
        self.assertEqual(root["measurement"], "http://testserver/api/mobile/measurement/")

    @override_settings(DEMO_READ_ONLY=False)
    def test_mobile_payments_follow_crm_balances_and_reverse_exact_fifo_allocations(self):
        self.login()
        older = DocOrder.objects.create(
            customer=self.customer, status="completed", is_completed=True, total_sum=100, paid_amount=30, debt_amount=100,
        )
        newer = DocOrder.objects.create(
            customer=self.customer, status="completed", is_completed=True, total_sum=50, debt_amount=50,
        )
        debt = CustomerDebt.objects.get(customer=self.customer)
        debt.total_debt = 120
        debt.save(update_fields=["total_debt"])
        detail_url = f"/api/mobile/debts/{self.customer.pk}/"
        history_url = f"{detail_url}payments/"
        detail = self.client.get(detail_url).json()
        self.assertEqual(set(detail), {"customer", "total_debt", "orders"})
        self.assertEqual(set(detail["orders"][0]), {"order_id", "debt_amount", "total_amount", "created_at"})
        self.assertEqual([row["debt_amount"] for row in detail["orders"]], [70, 50])

        result = self.client.post("/api/mobile/debts/pay/", {"customer_id": self.customer.pk, "amount": "90.00"})
        self.assertEqual((result.status_code, result.json()), (201, {"message": "ok"}))
        history = self.client.get(history_url).json()
        self.assertEqual(history["total_paid"], 90)
        self.assertEqual(set(history["results"][0]), {"id", "amount", "created_at", "created_by"})
        receipt = PaymentHistory.objects.get(pk=history["results"][0]["id"])
        self.assertEqual(receipt.amount, Decimal("90"))
        detail = self.client.get(detail_url).json()
        self.assertEqual(detail["total_debt"], 30)
        self.assertEqual([(row["order_id"], row["debt_amount"]) for row in detail["orders"]], [(newer.pk, 30)])
        self.assertNotContains(self.client.get("/payments/customer/list"), f"/payments/customer/update/{receipt.pk}")
        older.refresh_from_db()
        self.assertEqual((older.paid_amount, older.payment_status, older.debt_amount), (100, "paid", 100))

        delete_url = f"/api/mobile/debts/pay/{receipt.pk}/"
        # A later cash refund can consume the amount originally applied to an order.
        DocOrder.objects.filter(pk=newer.pk).update(paid_amount=10)
        self.assertEqual(self.client.delete(delete_url).status_code, 400)
        self.assertTrue(PaymentHistory.objects.filter(pk=receipt.pk).exists())
        self.assertEqual(DocOrder.objects.get(pk=older.pk).paid_amount, 100)
        self.assertEqual(CustomerDebt.objects.get(pk=debt.pk).total_debt, 30)
        DocOrder.objects.filter(pk=newer.pk).update(paid_amount=20)

        self.assertEqual(self.client.delete(delete_url).status_code, 204)
        self.assertEqual(self.client.get(history_url).json()["results"], [])
        self.assertEqual(self.client.get(detail_url).json()["total_debt"], 120)
        older.refresh_from_db()
        newer.refresh_from_db()
        self.assertEqual((older.paid_amount, newer.paid_amount), (30, 0))

    @override_settings(DEMO_READ_ONLY=False)
    def test_mobile_adjustment_and_old_debt_payment_keep_web_totals(self):
        self.login()
        CustomerDebt.objects.filter(customer=self.customer).update(total_debt=80)
        adjust = self.client.post("/api/mobile/debts/adjust/", {
            "customer_id": self.customer.pk, "amount": "60", "comment": "Correction",
        })
        self.assertEqual((adjust.status_code, adjust.json()), (201, {"message": "ok"}))
        detail_url = f"/api/mobile/debts/{self.customer.pk}/"
        history = self.client.get(f"{detail_url}adjustments/").json()
        self.assertEqual(history["results"][0]["amount"], -20)
        self.assertEqual(self.client.get(detail_url).json()["total_debt"], 60)

        result = self.client.post("/api/mobile/debts/pay/", {"customer_id": self.customer.pk, "amount": "100"})
        self.assertEqual(result.status_code, 201)
        receipt = PaymentHistory.objects.get()
        self.assertTrue(receipt.old_debt)
        self.assertEqual(receipt.amount, 60)
        self.assertEqual(self.client.get(detail_url).json()["total_debt"], 0)
        self.assertEqual(self.client.delete(f"/api/mobile/debts/pay/{receipt.pk}/").status_code, 204)
        self.assertEqual(self.client.get(detail_url).json()["total_debt"], 60)
        web_payment = PaymentHistory.objects.create(
            customer=self.customer, amount=15, payment_type="payment",
        )
        self.assertEqual(self.client.delete(f"/api/mobile/debts/pay/{web_payment.pk}/").status_code, 400)
        self.assertTrue(PaymentHistory.objects.filter(pk=web_payment.pk).exists())

    def test_dashboard_periods_use_completion_and_cash_ledger_local_dates(self):
        self.login()
        today = date(2024, 2, 29)
        midnight, end = day_bounds(today)
        january, _ = day_bounds(date(2024, 1, 31))
        _, prior_year_end = day_bounds(date(2023, 12, 31))
        for completed_at, sale_amount, status in (
            (midnight, 100, "completed"), (midnight - timedelta(seconds=1), 25, "completed"),
            (january, 35, "completed"), (prior_year_end - timedelta(seconds=1), 60, "completed"),
            (end, 80, "completed"), (midnight, 200, "pending"),
        ):
            order = DocOrder.objects.create(
                customer=self.customer, status=status, completed_at=completed_at, total_sum=sale_amount,
            )
            DocOrder.objects.filter(pk=order.pk).update(added_at=prior_year_end - timedelta(days=4))
        for collected_at, amount, source, payment_type in (
            (midnight, 30, "sale", "payment"), (midnight, 10, "manual", "payment"),
            (midnight - timedelta(seconds=1), 20, "manual", "payment"),
            (midnight, 110, "return", "payment"), (midnight, 120, "sale", "debt"), (end, 90, "manual", "payment"),
        ):
            payment = PaymentHistory.objects.create(
                customer=self.customer, amount=amount, source=source, payment_type=payment_type,
            )
            PaymentHistory.objects.filter(pk=payment.pk).update(added_at=collected_at)
        DocOrderReturn.objects.create(returned=True, completed_at=midnight, total_sum=12, return_amount=4)
        DocOrderReturn.objects.create(returned=False, completed_at=midnight, total_sum=999)

        with patch("django.utils.timezone.localdate", return_value=today):
            for period, bucket, length, sales, payments in (
                ("calendar-month", "days", 29, 125, 60), ("calendar-year", "months", 12, 160, 60),
                ("days", "days", 30, 160, 60), ("months", "months", 7, 220, 60),
            ):
                with self.subTest(period=period):
                    response = self.client.get(f"/api/analytics/trend/{period}/")
                    self.assertEqual(response.status_code, 200)
                    series = response.json()[0]
                    self.assertEqual(len(series[bucket]), length)
                    self.assertEqual(sum(series["sales"]), sales)
                    self.assertEqual(sum(series["payments"]), payments)
                    if bucket == "days":
                        self.assertEqual(series["sales"][-1], daily_summary(today).sold_sum)
                        self.assertEqual(series["payments"][-1], daily_summary(today).paid_total)
            context = self.client.get("/home").context
            self.assertEqual(context["total_sold_sum"], "160,00")
            self.assertEqual(context["total_paid_sum"], "60,00")
            self.assertEqual(context["total_order_return_sum"], "12,00")
            self.assertEqual(context["today_returns_count"], 1)
            self.assertEqual(context["today_returns_refund_sum"], "4,00")
        self.assertEqual(self.client.get("/api/analytics/trend/unknown/").status_code, 404)

    def test_dashboard_only_offers_completed_waybills(self):
        self.login()
        draft = DocOrder.objects.create(customer=self.customer)
        home = self.client.get("/home")
        self.assertContains(home, self.sale.waybill_number)
        self.assertContains(home, reverse("waybill-test", args=[self.sale.pk]))
        self.assertNotContains(home, reverse("waybill-test", args=[draft.pk]))
        self.assertEqual(self.client.get(reverse("waybill-test", args=[draft.pk])).status_code, 404)
        self.assertEqual(self.client.get(f"/api/sales/get-waybill/{draft.pk}").status_code, 409)
        with patch("src.services.waybill.ensure_waybill_pdf", return_value="/media/docs/sample.pdf") as pdf:
            self.assertRedirects(
                self.client.get(reverse("waybill-test", args=[self.sale.pk])),
                "/media/docs/sample.pdf", fetch_redirect_response=False,
            )
        pdf.assert_called_once()

    def test_theme_is_session_local(self):
        self.login()
        self.assertEqual(self.client.post(
            "/api/settings/theme/", '{"theme":"dark"}', content_type="application/json"
        ).status_code, 200)
        self.assertContains(self.client.get("/home"), 'data-theme-pref="dark"')
        self.operator.refresh_from_db()
        self.assertEqual(self.operator.theme, CustomUser.Theme.SYSTEM)


@skipUnless(getattr(settings, "ERP_DEMO", False), "Requires config.settings.demo")
class DemoSeedTests(TestCase):
    def test_command_refuses_reserved_name_on_unmarked_test_database(self):
        with override_settings(SETTINGS_MODULE="config.settings.demo", DEMO_DB_NAME=connection.settings_dict["NAME"]):
            with self.assertRaisesMessage(CommandError, "identity and provisioning marker"):
                call_command("seed_demo", reset=True, stdout=io.StringIO())

    def test_seed_idempotency_and_scoped_reset(self):
        from src.core.management.commands import seed_demo

        def populate():
            Customer.objects.create(first_name="Fresh fixture")
            return []

        with override_settings(SETTINGS_MODULE="config.settings.demo", DEMO_DB_NAME=connection.settings_dict["NAME"]), patch.object(
            seed_demo, "verify_database"
        ), patch("src.services.demo_data.build_dataset", side_effect=populate) as build:
            out = io.StringIO()
            with self.assertRaisesMessage(CommandError, "no previous seed"):
                call_command("seed_demo", reset=True, stdout=out)
            call_command("seed_demo", stdout=out)
            first = Customer.objects.get().pk
            call_command("seed_demo", stdout=out)
            self.assertEqual(build.call_count, 1)
            Customer.objects.create(first_name="Visitor edit")
            # TestCase adds an outer transaction; the operator command runs outside one.
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            call_command("seed_demo", reset=True, stdout=out)
            self.assertEqual(Customer.objects.get().first_name, "Fresh fixture")
            self.assertGreater(Customer.objects.get().pk, first)
