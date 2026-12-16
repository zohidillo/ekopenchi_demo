import datetime
from decimal import Decimal

from django.contrib.messages import get_messages
from django.urls import NoReverseMatch, reverse
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.html import escape

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase
from src.mobile_api.debts.services import sync_customer_debt
from src.services.manual_debt import create_manual_debt, delete_manual_debt

LIST_URL = "/payments/manual-debt/list"
CREATE_URL = "/payments/manual-debt/create"


def messages_of(response):
    return " | ".join(str(message) for message in get_messages(response.wsgi_request))


class ManualDebtTests(WebFixtureTestCase):
    def post_data(self, **overrides):
        data = {
            "customer": self.customer.pk,
            "amount": "150000",
            "debt_date": timezone.localdate().isoformat(),
            "note": "Zaryadlovchi, 2-do'kon",
        }
        data.update(overrides)
        return data

    def add_debt(self, customer=None, amount="150000.00"):
        return create_manual_debt(
            customer=customer or self.customer, amount=Decimal(amount), debt_date=timezone.localdate(),
            note="Zaryadlovchi", user=self.user)

    def pay_old_debt(self, customer, amount):
        return self.client.post("/payments/customer/create", {
            "customer": customer.pk, "amount": str(amount), "old_debt": "on"})

    def test_manual_debt_increases_customer_debt(self):
        before = self.customer_debt()
        response = self.client.post(CREATE_URL, self.post_data(), follow=True)

        self.assertRedirects(response, LIST_URL)
        self.assertIn("Qarz qo'shildi", messages_of(response))
        self.assertEqual(self.customer_debt(), before + Decimal("150000.00"))
        debt = core_models.CustomerManualDebt.objects.get(customer=self.customer)
        self.assertEqual(debt.created_by, self.user)
        self.assertEqual(debt.debt_date, timezone.localdate())

    def test_manual_debt_creates_customer_debt_row_if_missing(self):
        customer = core_models.Customer.objects.create(first_name="Yangi", last_name="Haridor")
        core_models.CustomerDebt.objects.filter(customer=customer).delete()  # the signal creates one; drop it
        self.assertFalse(core_models.CustomerDebt.objects.filter(customer=customer).exists())

        self.client.post(CREATE_URL, self.post_data(customer=customer.pk, amount="20000"))

        self.assertEqual(self.customer_debt(customer), Decimal("20000.00"))

    def test_manual_debt_requires_date(self):
        response = self.client.post(CREATE_URL, self.post_data(debt_date=""))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, escape("Sana majburiy."))
        self.assertFalse(core_models.CustomerManualDebt.objects.filter(customer=self.customer).exists())

    def test_manual_debt_date_cannot_be_in_future(self):
        tomorrow = timezone.localdate() + datetime.timedelta(days=1)
        response = self.client.post(CREATE_URL, self.post_data(debt_date=tomorrow.isoformat()))

        self.assertContains(response, escape("Sana kelajakda bo'lishi mumkin emas."))
        self.assertFalse(core_models.CustomerManualDebt.objects.filter(customer=self.customer).exists())

    def test_manual_debt_requires_note(self):
        response = self.client.post(CREATE_URL, self.post_data(note="   "))

        self.assertContains(response, escape("Izoh majburiy"))
        self.assertFalse(core_models.CustomerManualDebt.objects.filter(customer=self.customer).exists())

    def test_manual_debt_amount_must_be_positive(self):
        for amount in ("0", "-5"):
            with self.subTest(amount=amount):
                response = self.client.post(CREATE_URL, self.post_data(amount=amount))
                self.assertContains(response, escape("Summa 0 dan katta bo'lishi kerak."))
        self.assertFalse(core_models.CustomerManualDebt.objects.filter(customer=self.customer).exists())

        with self.assertRaises(IntegrityError), transaction.atomic():
            core_models.CustomerManualDebt.objects.create(
                customer=self.customer, amount=Decimal("0"), debt_date=timezone.localdate(), note="x")

    def test_manual_debt_delete_reverses_balance(self):
        debt = self.add_debt()
        before = self.customer_debt()

        response = self.client.post(f"/payments/manual-debt/delete/{debt.pk}", follow=True)

        self.assertRedirects(response, LIST_URL)
        self.assertIn("Qarz o'chirildi", messages_of(response))
        self.assertEqual(self.customer_debt(), before - Decimal("150000.00"))
        self.assertFalse(core_models.CustomerManualDebt.objects.filter(pk=debt.pk).exists())

    def test_manual_debt_has_no_edit_route(self):
        with self.assertRaises(NoReverseMatch):
            reverse("manual-debt-update", args=[self.manual_debt.pk])
        response = self.client.get(f"/payments/manual-debt/update/{self.manual_debt.pk}")
        self.assertEqual(response.status_code, 404)
        response = self.client.get(LIST_URL)
        self.assertNotContains(response, "/payments/manual-debt/update/")
        self.assertNotContains(response, "bi-pencil-square")

    def test_manual_debt_delete_after_partial_payment_subtracts_amount(self):
        customer = core_models.Customer.objects.create(first_name="Yangi", last_name="Haridor")
        debt = self.add_debt(customer=customer, amount="150000.00")
        self.pay_old_debt(customer, "50000")
        self.assertEqual(self.customer_debt(customer), Decimal("100000.00"))

        response = self.client.post(f"/payments/manual-debt/delete/{debt.pk}", follow=True)

        self.assertRedirects(response, LIST_URL)
        self.assertIn("Qarz o'chirildi", messages_of(response))
        self.assertIn("Diqqat: haridor balansida 50000.00 so'm ortiqcha to'lov qoldi.", messages_of(response))
        self.assertContains(response, "alert-warning")
        self.assertFalse(core_models.CustomerManualDebt.objects.filter(pk=debt.pk).exists())
        self.assertEqual(self.customer_debt(customer), Decimal("-50000.00"))

    def test_manual_debt_delete_works_when_debt_row_missing(self):
        customer = core_models.Customer.objects.create(first_name="Yangi", last_name="Haridor")
        debt = self.add_debt(customer=customer, amount="20000.00")
        core_models.CustomerDebt.objects.filter(customer=customer).delete()

        new_total = delete_manual_debt(manual_debt=debt, user=self.user)

        self.assertEqual(new_total, Decimal("-20000.00"))
        self.assertFalse(core_models.CustomerManualDebt.objects.filter(pk=debt.pk).exists())
        self.assertEqual(core_models.CustomerDebt.objects.filter(customer=customer).count(), 1)
        self.assertEqual(self.customer_debt(customer), Decimal("-20000.00"))

    def test_manual_debt_delete_requires_post(self):
        debt = self.add_debt()

        response = self.client.get(f"/payments/manual-debt/delete/{debt.pk}")

        self.assertEqual(response.status_code, 405)
        self.assertTrue(core_models.CustomerManualDebt.objects.filter(pk=debt.pk).exists())

    def test_manual_debt_can_be_paid_with_old_debt_payment(self):
        customer = core_models.Customer.objects.create(first_name="Yangi", last_name="Haridor")
        self.add_debt(customer=customer, amount="150000.00")

        response = self.pay_old_debt(customer, "50000")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.customer_debt(customer), Decimal("100000.00"))
        payment = core_models.PaymentHistory.objects.get(customer=customer)
        self.assertTrue(payment.old_debt)
        self.assertEqual(payment.amount, Decimal("50000.00"))

        # the payment form limits an "old debt" payment to the balance (manual debt included)
        response = self.pay_old_debt(customer, "100001")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.customer_debt(customer), Decimal("100000.00"))

    def test_manual_debt_list_filter_by_customer_and_date(self):
        old = create_manual_debt(
            customer=self.customer, amount=Decimal("1000"), debt_date=datetime.date(2026, 1, 10),
            note="Eski", user=self.user)
        new = create_manual_debt(
            customer=self.customer, amount=Decimal("2000"), debt_date=datetime.date(2026, 3, 5),
            note="Yangi", user=self.user)

        response = self.client.get(LIST_URL, {"customer": self.customer.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["object_list"]), {old, new})
        self.assertEqual(response.context["total_amount"], Decimal("3000.00"))
        self.assertNotIn(self.manual_debt, response.context["object_list"])

        response = self.client.get(LIST_URL, {
            "customer": self.customer.pk, "debt_date_after": "2026-02-01", "debt_date_before": "2026-03-31"})
        self.assertEqual(list(response.context["object_list"]), [new])
        self.assertEqual(response.context["total_amount"], Decimal("2000.00"))
        self.assertContains(response, "Yangi")
        self.assertNotContains(response, "Eski")

    def test_manual_debt_pages_require_login(self):
        self.client.logout()
        for url in (LIST_URL, CREATE_URL):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], f"/?next={url}")
        response = self.client.post(f"/payments/manual-debt/delete/{self.manual_debt.pk}")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(core_models.CustomerManualDebt.objects.filter(pk=self.manual_debt.pk).exists())

    def test_customer_detail_shows_manual_debts_without_n_plus_1(self):
        customer = core_models.Customer.objects.create(first_name="Yangi", last_name="Haridor")
        url = f"/customers/{customer.pk}"
        self.add_debt(customer=customer, amount="1000")

        # 6 + the counts of payments and manual debts (card, "Ko'proq ko'rish") + the debt card (debt_breakdown:
        # 4 aggregates + 1 row) + the Telegram block: link, pending requests, last notifications
        with self.assertNumQueries(16):
            response = self.client.get(url)
        self.assertContains(response, "Zaryadlovchi")
        self.assertEqual(len(response.context["manual_debts"]), 1)

        for _ in range(4):
            self.add_debt(customer=customer, amount="1000")

        with self.assertNumQueries(16):
            response = self.client.get(url)
        self.assertEqual(len(response.context["manual_debts"]), 5)

    def test_mobile_sync_keeps_manual_debts(self):
        customer = core_models.Customer.objects.create(first_name="Yangi", last_name="Haridor")
        self.add_debt(customer=customer, amount="150000.00")
        order = self.make_order(quantity=2, customer=customer)  # 2 x 10 000
        self.complete(order)
        self.assertEqual(self.customer_debt(customer), Decimal("170000.00"))

        with transaction.atomic():
            sync_customer_debt(customer)

        self.assertEqual(self.customer_debt(customer), Decimal("170000.00"))
