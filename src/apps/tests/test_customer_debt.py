"""Debt breakdown of the customer bot (src/services/customer_debt.py): the parts must explain CustomerDebt.total_debt."""
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase
from src.services.customer_debt import (
    customer_debt_payments, customer_manual_debts, customer_open_orders, customer_orders, debt_breakdown,
)
from src.services.manual_debt import create_manual_debt, delete_manual_debt
from src.services.order_return import complete_order_return


class CustomerHistoryMixin:
    """A customer whose debt went through every path of the program: sale on debt, return, payment against the
    order, manual debt and a payment against it (the web views and services the shop really uses)."""

    PRICE = Decimal("250000.00")

    def new_customer(self, first_name="Erkin", last_name="Valiyev", phone="+998 91 168-11-00"):
        return core_models.Customer.objects.create(first_name=first_name, last_name=last_name, phone_number=phone)

    def stock_item(self, price=None, quantity=50):
        product = core_models.Product.objects.create(
            name=f"Oyna {core_models.Product.objects.count()}", category=self.category, measurement=self.measurement)
        return doc_models.Warehouse.objects.create(product=product, quantity=quantity, sell_price=price or self.PRICE)

    def sell(self, customer, quantity, paid=Decimal("0"), warehouse=None):
        warehouse = warehouse or self.stock_item()
        order = self.make_order(quantity=quantity, paid_amount=paid, warehouse=warehouse, customer=customer)
        self.complete(order)
        return order

    def pay(self, customer, amount, order=None):
        data = {"customer": customer.pk, "amount": str(amount)}
        if order is not None:
            data["doc_order"] = order.pk
        else:
            data["old_debt"] = "on"
        response = self.client.post("/payments/customer/create", data)
        self.assertEqual(response.status_code, 302, response.content[:500])

    def return_items(self, order, quantity):
        item = order.items.get()
        order_return = doc_models.DocOrderReturn.objects.create(doc_order=order, reason="Nuqson")
        doc_models.DocOrderReturnItem.objects.create(return_order=order_return, product=item.product, quantity=quantity)
        return complete_order_return(order_return)

    def add_manual_debt(self, customer, amount, note="Zaryadlovchi, 2-do'kon"):
        return create_manual_debt(customer=customer, amount=Decimal(amount), debt_date=timezone.localdate(),
                                  note=note, user=self.user)

    def full_history(self, customer):
        """sale 4 x 250 000 on debt -> return 1 -> 300 000 paid on it -> second sale 350 000 fully paid ->
        manual debt 650 000 -> 150 000 paid against it. Balance: 450 000 + 500 000 = 950 000."""
        order = self.sell(customer, 4)
        self.return_items(order, 1)
        self.pay(customer, "300000", order=order)
        paid_order = self.sell(customer, 1, paid=Decimal("350000"), warehouse=self.stock_item(Decimal("350000")))
        self.add_manual_debt(customer, "650000")
        self.pay(customer, "150000")
        return order, paid_order


class DebtBreakdownTests(CustomerHistoryMixin, WebFixtureTestCase):
    def test_breakdown_parts_sum_to_total(self):
        customer = self.new_customer()
        order, _ = self.full_history(customer)
        b = debt_breakdown(customer)
        total = core_models.CustomerDebt.objects.get(customer=customer).total_debt
        self.assertEqual(b.total, total)
        self.assertEqual(b.total, Decimal("950000"))
        self.assertEqual(b.from_purchases, Decimal("450000"))  # 750 000 after the return − 300 000 paid
        self.assertEqual(b.open_orders_count, 1)
        self.assertEqual(b.manual_added, Decimal("650000"))
        self.assertEqual(b.old_debt_paid, Decimal("150000"))
        self.assertEqual(b.additional, Decimal("500000"))
        self.assertEqual(b.legacy, Decimal("0"))
        self.assertEqual(b.from_purchases + b.additional, total)
        self.assertEqual(b.manual_added - b.old_debt_paid + b.legacy, b.additional)
        self.assertEqual(b.last_payment_amount, Decimal("150000"))

    def test_breakdown_return_with_money_back(self):
        """A return larger than what is still owed: the debt part goes to 0 and the rest is money back."""
        customer = self.new_customer()
        order = self.sell(customer, 4, paid=Decimal("400000"))  # 1 000 000, 600 000 owed
        self.return_items(order, 3)  # 750 000 back: 600 000 off the debt, 150 000 in cash
        b = debt_breakdown(customer)
        self.assertEqual((b.total, b.from_purchases, b.open_orders_count, b.legacy),
                         (Decimal("0"), Decimal("0"), 0, Decimal("0")))

    def test_breakdown_overpaid_customer_shows_zero_not_negative_parts(self):
        customer = self.new_customer()
        self.sell(customer, 1, paid=self.PRICE)  # fully paid sale, no debt row change
        manual = self.add_manual_debt(customer, "150000")
        self.pay(customer, "50000")
        delete_manual_debt(manual_debt=manual, user=self.user)  # balance −50 000: the shop owes the customer
        b = debt_breakdown(customer)
        self.assertEqual(b.total, Decimal("-50000"))
        self.assertEqual(b.from_purchases, Decimal("0"))
        self.assertEqual(b.open_orders_count, 0)
        self.assertEqual(b.manual_added, Decimal("0"))
        self.assertEqual(b.overpaid, Decimal("50000"))
        self.assertEqual(b.legacy, Decimal("0"))
        self.assertEqual(b.from_purchases + b.additional, b.total)

    def test_breakdown_legacy_debt_is_reported(self):
        customer = self.new_customer()
        self.sell(customer, 1)
        # debt written before this program existed (old code / admin): not explained by any order or manual debt
        core_models.CustomerDebt.objects.filter(customer=customer).update(total_debt=Decimal("400000"))
        b = debt_breakdown(customer)
        self.assertEqual(b.from_purchases, Decimal("250000"))
        self.assertEqual(b.additional, Decimal("150000"))
        self.assertEqual(b.legacy, Decimal("150000"))

    def test_breakdown_customer_without_debt_row(self):
        customer = self.new_customer()
        b = debt_breakdown(customer)
        self.assertEqual((b.total, b.from_purchases, b.additional, b.legacy, b.open_orders_count),
                         (Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"), 0))
        self.assertIsNone(b.last_payment_amount)

    def test_breakdown_query_count_constant(self):
        small = self.new_customer(first_name="Kam")
        self.sell(small, 1)
        with CaptureQueriesContext(connection) as few:
            debt_breakdown(small)
        big = self.new_customer(first_name="Ko'p")
        self.full_history(big)
        for _ in range(4):
            self.sell(big, 1)
            self.add_manual_debt(big, "1000")
        with CaptureQueriesContext(connection) as many:
            debt_breakdown(big)
        self.assertEqual(len(few), len(many))
        self.assertLessEqual(len(many), 5)

    def test_pages_only_this_customer_newest_first(self):
        customer = self.new_customer()
        other = self.new_customer(first_name="Boshqa", phone="")
        orders = [self.sell(customer, 1) for _ in range(7)]
        self.sell(other, 1)
        page1 = customer_orders(customer, 1)
        self.assertEqual((page1.page, page1.pages, page1.total_count, page1.start), (1, 2, 7, 1))
        self.assertEqual([o.pk for o in page1.rows], [o.pk for o in reversed(orders)][:5])
        page2 = customer_orders(customer, 99)  # clamped to the last page
        self.assertEqual((page2.page, len(page2.rows), page2.start), (2, 2, 6))
        self.pay(customer, str(self.PRICE), order=orders[0])
        self.assertEqual(customer_open_orders(customer).total_count, 6)

        self.pay(customer, "100000", order=orders[1])
        self.add_manual_debt(customer, "5000")
        self.pay(customer, "5000")
        payments, total_paid = customer_debt_payments(customer)
        self.assertEqual(total_paid, Decimal("355000"))
        self.assertEqual([p.amount for p in payments.rows], [Decimal("5000"), Decimal("100000"), self.PRICE])
        self.assertTrue(payments.rows[0].old_debt)
        self.assertEqual(payments.rows[1].doc_order.waybill_number, orders[1].waybill_number)
        self.assertEqual(customer_manual_debts(customer).total_count, 1)
        self.assertEqual(customer_manual_debts(other).total_count, 0)
