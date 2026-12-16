"""Customer page: the "Umumiy qarz" card breakdown, the short lists with "Ko'proq ko'rish", the prefilled manual
debt form (src/apps/core/views/customers/customer.py, templates/pages/customers/customer/detail.html)."""
import re
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

import src.core.models as core_models
from src.apps.tests.base import WebFixtureTestCase
from src.apps.tests.test_customer_debt import CustomerHistoryMixin
from src.services.customer_debt import debt_breakdown


def money(text):
    return Decimal(text.replace(",", "").replace("so'm", "").strip())


def debt_card(response):
    """{line name: amount} of the card lines and the big number."""
    page = response.content.decode()
    lines = {name: money(value) for name, value in re.findall(r'data-debt-line="(\w+)">([^<]+)<', page)}
    big = re.search(r'kpi-value[^"]*">([^<]+)<span class="money-suffix">', page).group(1)
    return lines, money(big)


class CustomerDebtCardTests(CustomerHistoryMixin, WebFixtureTestCase):
    def test_customer_detail_debt_card_lines_add_up(self):
        customer = self.new_customer()
        self.sell(customer, 2)  # 500 000 on debt
        self.add_manual_debt(customer, "300000")
        self.pay(customer, "100000")  # an "old debt" payment against the manual debt
        response = self.client.get(f"/customers/{customer.pk}")
        self.assertEqual(response.status_code, 200)
        lines, big = debt_card(response)
        b = debt_breakdown(customer)
        self.assertEqual(big, b.total)
        self.assertEqual(big, Decimal("700000"))
        self.assertEqual(lines, {"purchases": Decimal("500000"), "additional": Decimal("200000")})
        self.assertEqual(sum(lines.values()), big)
        self.assertContains(response, "Xariddan")
        self.assertContains(response, "Qo'shimcha qarzdan")
        self.assertNotContains(response, "Avvalgi qarz")

    def test_customer_detail_debt_card_shows_legacy_only_when_nonzero(self):
        customer = self.new_customer()
        self.sell(customer, 1)
        self.add_manual_debt(customer, "100000")
        # debt that came from outside the program (old system, admin site): only the balance knows it
        core_models.CustomerDebt.objects.filter(customer=customer).update(total_debt=Decimal("400000"))
        response = self.client.get(f"/customers/{customer.pk}")
        lines, big = debt_card(response)
        self.assertEqual(big, Decimal("400000"))
        self.assertEqual(lines, {"purchases": Decimal("250000"), "additional": Decimal("100000"),
                                 "legacy": Decimal("50000")})
        self.assertEqual(sum(lines.values()), big)
        self.assertContains(response, "Avvalgi qarz")

    def test_customer_detail_debt_card_zero_debt(self):
        customer = self.new_customer()
        response = self.client.get(f"/customers/{customer.pk}")
        lines, big = debt_card(response)
        self.assertEqual(big, Decimal("0"))
        self.assertEqual(lines, {})
        self.assertContains(response, "Qarz yo'q")
        self.assertNotContains(response, "Ortiqcha to'lov")

    def test_customer_detail_debt_card_overpaid(self):
        customer = self.new_customer()
        self.add_manual_debt(customer, "100000")
        self.pay(customer, "100000")
        core_models.CustomerDebt.objects.filter(customer=customer).update(total_debt=Decimal("-30000"))
        response = self.client.get(f"/customers/{customer.pk}")
        lines, big = debt_card(response)
        self.assertEqual(big, Decimal("-30000"))
        self.assertEqual(lines["purchases"], Decimal("0"))  # never a negative "Xariddan"
        self.assertEqual(sum(lines.values()), big)
        self.assertContains(response, "Ortiqcha to'lov")


class CustomerPageQueryTests(CustomerHistoryMixin, WebFixtureTestCase):
    def fill(self, customer, rows):
        """`rows` rows in every list of the customer page: orders, payments, manual debts, Telegram messages."""
        for _ in range(rows):
            order = self.make_order(quantity=1, customer=customer)
            core_models.PaymentHistory.objects.create(
                customer=customer, doc_order=order, amount=Decimal("1000"), payment_type="payment", created_by=self.user)
            core_models.CustomerManualDebt.objects.create(
                customer=customer, amount=Decimal("1000"), debt_date=timezone.localdate(), note="x", created_by=self.user)
            core_models.CustomerNotification.objects.create(
                customer=customer, kind="waybill", doc_order=order, created_by=self.user)

    def page_queries(self, customer):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(f"/customers/{customer.pk}")
        self.assertEqual(response.status_code, 200)
        return len(queries)

    def test_customer_detail_query_count_constant_with_more_rows(self):
        small, big = self.new_customer(phone="+998 90 000-00-01"), self.new_customer("Bek", phone="+998 90 000-00-02")
        self.fill(small, 1)
        self.fill(big, 30)
        self.assertEqual(self.page_queries(small), self.page_queries(big))


class CustomerPageListsTests(CustomerHistoryMixin, WebFixtureTestCase):
    """The three long lists of the customer page show the latest 10; "Ko'proq ko'rish" opens the filtered list."""

    def payments(self, customer, rows):
        return [core_models.PaymentHistory.objects.create(
            customer=customer, amount=Decimal(1000 + i), payment_type="payment", old_debt=True, created_by=self.user)
            for i in range(rows)]

    def manual_debts(self, customer, rows):
        return [core_models.CustomerManualDebt.objects.create(
            customer=customer, amount=Decimal(500 + i), debt_date=timezone.localdate(), note=f"qarz {i}",
            created_by=self.user) for i in range(rows)]

    def notifications(self, customer, rows):
        return [core_models.CustomerNotification.objects.create(customer=customer, kind="payment")
                for _ in range(rows)]

    def test_customer_page_shows_only_latest_10_payments_and_more_link(self):
        customer = self.new_customer()
        rows = self.payments(customer, 12)
        response = self.client.get(f"/customers/{customer.pk}")
        shown = response.context["payments"]
        self.assertEqual([p.pk for p in shown], [p.pk for p in reversed(rows)][:10])  # newest first
        self.assertTrue(response.context["payments_more"])
        self.assertContains(response, f'href="/payments/customer/list?customer={customer.pk}"')
        self.assertContains(response, "Ko'proq ko'rish (12)")
        self.assertContains(response, "<span class=\"kpi-value\">12</span>", html=False)  # the card keeps the full count

    def test_more_link_hidden_when_10_or_less(self):
        customer = self.new_customer()
        self.payments(customer, 10)
        self.manual_debts(customer, 10)
        self.notifications(customer, 10)
        response = self.client.get(f"/customers/{customer.pk}")
        self.assertEqual(len(response.context["payments"]), 10)
        self.assertEqual(len(response.context["manual_debts"]), 10)
        self.assertEqual(len(response.context["tg_notifications"]), 10)
        self.assertNotContains(response, "data-more-link")

    def test_more_links_of_manual_debts_and_notifications(self):
        customer = self.new_customer()
        self.manual_debts(customer, 11)
        self.notifications(customer, 11)
        response = self.client.get(f"/customers/{customer.pk}")
        self.assertEqual(len(response.context["manual_debts"]), 10)
        self.assertEqual(len(response.context["tg_notifications"]), 10)
        self.assertContains(response, f'href="/payments/manual-debt/list?customer={customer.pk}"')
        self.assertContains(response, "Ko'proq ko'rish (11)")
        self.assertContains(response, f'href="/customers/{customer.pk}/telegram-xabarlar/"')

    def test_payments_list_filtered_by_customer_paginated_by_20(self):
        customer = self.new_customer()
        rows = self.payments(customer, 25)
        self.payments(self.customer, 3)  # another customer's rows stay out
        response = self.client.get(f"/payments/customer/list?customer={customer.pk}")
        self.assertEqual(response.status_code, 200)
        page = response.context["page_obj"]
        self.assertEqual(page.paginator.count, 25)
        self.assertEqual(len(page.object_list), 20)
        # the same order as the customer page: newest first
        self.assertEqual([p.pk for p in page.object_list], [p.pk for p in reversed(rows)][:20])
        self.assertContains(response, f"customer={customer.pk}&amp;page=2")  # pagination keeps the filter
        second = self.client.get(f"/payments/customer/list?customer={customer.pk}&page=2")
        self.assertEqual(len(second.context["page_obj"].object_list), 5)

    def test_manual_debt_list_filtered_by_customer(self):
        customer = self.new_customer()
        self.manual_debts(customer, 22)
        response = self.client.get(f"/payments/manual-debt/list?customer={customer.pk}")
        self.assertEqual(response.status_code, 200)
        page = response.context["page_obj"]
        self.assertEqual(page.paginator.count, 22)
        self.assertEqual(len(page.object_list), 20)
        self.assertTrue(all(row.customer_id == customer.pk for row in page.object_list))
        self.assertEqual(response.context["total_amount"], sum(Decimal(500 + i) for i in range(22)))  # "Jami"
        detail = self.client.get(f"/customers/{customer.pk}")
        self.assertEqual([d.pk for d in detail.context["manual_debts"]], [d.pk for d in page.object_list][:10])

    def test_filter_ui_shows_selected_customer(self):
        customer = self.new_customer()
        self.payments(customer, 1)
        self.manual_debts(customer, 1)
        for url in ("/payments/customer/list", "/payments/manual-debt/list"):
            response = self.client.get(f"{url}?customer={customer.pk}")
            self.assertContains(response, f'<option value="{customer.pk}" selected>Erkin Valiyev</option>', html=True)
            self.assertContains(response, "data-customer-chip")  # phones: the filter is in a sheet, the chip says why
            self.assertContains(response, f'href="{url}"')  # "Tozalash"

    def test_customer_notifications_page_paginates_20_and_404_unknown(self):
        customer = self.new_customer()
        order = self.sell(customer, 1)
        self.notifications(self.customer, 2)  # another customer
        for _ in range(24):
            core_models.CustomerNotification.objects.create(
                customer=customer, kind="waybill", doc_order=order, created_by=self.user, status="sent")
        url = f"/customers/{customer.pk}/telegram-xabarlar/"
        with CaptureQueriesContext(connection) as first:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        page = response.context["page_obj"]
        self.assertEqual(page.paginator.count, 24)
        self.assertEqual(len(page.object_list), 20)
        self.assertContains(response, "Telegram xabarlar — Erkin Valiyev")
        self.assertContains(response, order.waybill_number)
        self.assertContains(response, f'href="/customers/{customer.pk}"')  # back to the customer page
        with CaptureQueriesContext(connection) as second:
            self.assertEqual(len(self.client.get(url + "?page=2").context["page_obj"].object_list), 4)
        self.assertEqual(len(first), len(second))  # doc_order and created_by come with the rows
        self.assertEqual(self.client.get("/customers/999999/telegram-xabarlar/").status_code, 404)


class CustomerPageAddButtonsTests(CustomerHistoryMixin, WebFixtureTestCase):
    """"Qo'lda qarz" / "To'lov qabul qilish" / "Yangi sotuv" on the customer page open the form with this customer
    chosen; a saved manual debt or payment returns to the customer page."""

    def debt_post(self, customer, **extra):
        return {"customer": customer.pk, "amount": "70000", "debt_date": timezone.localdate().isoformat(),
                "note": "Oyna, 3-do'kon", **extra}

    def test_customer_page_buttons_carry_the_customer(self):
        customer = self.new_customer()
        response = self.client.get(f"/customers/{customer.pk}")
        back = f"next=/customers/{customer.pk}"
        self.assertContains(response, f'href="/payments/manual-debt/create?customer={customer.pk}&amp;{back}"', count=2)
        self.assertContains(response, f'href="/payments/customer/create?customer={customer.pk}&amp;{back}"')
        self.assertContains(response, f'href="/document/sales/create?customer={customer.pk}"')

    def test_manual_debt_form_prefilled_from_customer_page(self):
        customer = self.new_customer()
        self.add_manual_debt(customer, "120000")
        response = self.client.get(f"/payments/manual-debt/create?customer={customer.pk}&next=/customers/{customer.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["customer"], customer.pk)
        self.assertContains(response, 'value="Erkin Valiyev"')  # the combobox shows the name
        self.assertContains(response, f'name="customer"\n                                   value="{customer.pk}"')
        self.assertContains(response, "Hozirgi qarzi: 120,000.00 so'm")
        self.assertContains(response, f'<input type="hidden" name="next" value="/customers/{customer.pk}">', html=True)

    def test_manual_debt_save_returns_to_customer_page(self):
        customer = self.new_customer()
        url = f"/payments/manual-debt/create?customer={customer.pk}&next=/customers/{customer.pk}"
        # a failed POST keeps next in the re-rendered form
        failed = self.client.post(url, self.debt_post(customer, amount="0", next=f"/customers/{customer.pk}"))
        self.assertEqual(failed.status_code, 200)
        self.assertContains(failed, f'<input type="hidden" name="next" value="/customers/{customer.pk}">', html=True)
        response = self.client.post(url, self.debt_post(customer, next=f"/customers/{customer.pk}"))
        self.assertRedirects(response, f"/customers/{customer.pk}", fetch_redirect_response=False)
        page = self.client.get(f"/customers/{customer.pk}")
        self.assertEqual(page.context["manual_debts"][0].note, "Oyna, 3-do'kon")  # the new row on top
        self.assertEqual(self.customer_debt(customer), Decimal("70000"))

    def test_manual_debt_next_rejects_external_url(self):
        customer = self.new_customer()
        for bad in ("https://evil.example/", "//evil.example/x", "javascript:alert(1)"):
            form = self.client.get(f"/payments/manual-debt/create?next={bad}")
            self.assertNotContains(form, 'name="next"')
            response = self.client.post("/payments/manual-debt/create", self.debt_post(customer, next=bad))
            self.assertRedirects(response, "/payments/manual-debt/list", fetch_redirect_response=False)

    def test_manual_debt_invalid_customer_param_ignored(self):
        for value in ("999999", "abc", "", "1;DROP"):
            response = self.client.get(f"/payments/manual-debt/create?customer={value}")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("customer", response.context["form"].initial)
            self.assertContains(response, "Haridorni ro'yxatdan tanlang")

    def test_payment_from_customer_page_returns_there(self):
        customer = self.new_customer()
        self.add_manual_debt(customer, "100000")
        response = self.client.post(f"/payments/customer/create?customer={customer.pk}", {
            "customer": customer.pk, "amount": "40000", "old_debt": "on", "next": f"/customers/{customer.pk}"})
        self.assertRedirects(response, f"/customers/{customer.pk}", fetch_redirect_response=False)
        self.assertEqual(self.customer_debt(customer), Decimal("60000"))

    def test_new_sale_prefilled_from_customer_page(self):
        customer = self.new_customer()
        response = self.client.get(f"/document/sales/create?customer={customer.pk}")
        self.assertEqual(response.context["doc_order_form"].initial["customer"], customer.pk)
        self.assertContains(response, 'value="Erkin Valiyev"')
        self.assertNotIn("customer", self.client.get("/document/sales/create?customer=x").context["doc_order_form"].initial)
