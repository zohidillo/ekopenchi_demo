import html
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models
from src.services.doc_order_service import DocOrderService
from src.services.manual_debt import create_manual_debt

MANAGEMENT_FORM = {
    "form-MIN_NUM_FORMS": "0",
    "form-MAX_NUM_FORMS": "1000",
}


def shown_text(response):
    """What the user reads after a request: the toasts plus the page text (field errors live under the fields)."""
    from django.contrib.messages import get_messages
    toasts = " | ".join(str(message) for message in get_messages(response.wsgi_request))
    return toasts + " | " + html.unescape(response.content.decode())


def formset_data(rows, initial=0):
    """Builds POST data of a formset with the default "form" prefix (the one the templates use)."""
    data = {"form-TOTAL_FORMS": str(len(rows)), "form-INITIAL_FORMS": str(initial), **MANAGEMENT_FORM}
    for index, row in enumerate(rows):
        for key, value in row.items():
            data[f"form-{index}-{key}"] = value
    return data


class WebFixtureTestCase(TestCase):
    """One small but complete data set, created through the real model APIs so save() logic runs."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_superuser(username="web_admin", password="pass12345")

        cls.customer = core_models.Customer.objects.create(first_name="Ali", last_name="Valiyev", created_by=cls.user)
        cls.category = core_models.ProductCategory.objects.create(name="Profil")
        cls.measurement = core_models.ProductMeasurement.objects.create(name="dona")
        cls.product1 = core_models.Product.objects.create(
            name="Rama 60", category=cls.category, measurement=cls.measurement)
        cls.product2 = core_models.Product.objects.create(
            name="Stvorka 60", category=cls.category, measurement=cls.measurement)

        cls.warehouse1 = doc_models.Warehouse.objects.create(
            product=cls.product1, quantity=100, sell_price=Decimal("10000.00"))
        cls.warehouse2 = doc_models.Warehouse.objects.create(
            product=cls.product2, quantity=100, sell_price=Decimal("5000.00"))

        cls.pending_order = cls.make_order(quantity=2)
        cls.pending_item = cls.pending_order.items.get()

        cls.completed_order = cls.make_order(quantity=3, paid_amount=Decimal("10000.00"))
        cls.complete(cls.completed_order)
        cls.completed_item = cls.completed_order.items.get()

        cls.purchase = doc_models.DocPurchase.objects.create(supplier="Zavod", created_by=cls.user)
        doc_models.DocPurchaseItem.objects.create(
            doc_purchase=cls.purchase, product=cls.product1, quantity=10, purchase_price=Decimal("7000.00"))
        cls.purchase.paid_amount = Decimal("20000.00")
        cls.purchase.status = "completed"
        cls.purchase.save()

        cls.purchase_return = doc_models.DocPurchaseReturn.objects.create(
            doc_purchase=cls.purchase, reason="defective", created_by=cls.user)
        doc_models.DocPurchaseReturnItem.objects.create(
            doc_purchase_return=cls.purchase_return, product=cls.product1, quantity=1,
            purchase_price=Decimal("7000.00"))

        cls.order_return = doc_models.DocOrderReturn.objects.create(
            doc_order=cls.completed_order, reason="Nuqson", created_by=cls.user)
        doc_models.DocOrderReturnItem.objects.create(
            return_order=cls.order_return, product=cls.warehouse1, quantity=1)

        cls.auto_customer_payment = core_models.PaymentHistory.objects.filter(doc_order=cls.completed_order).first()
        cls.auto_organization_payment = core_models.OrganizationPaymentHistory.objects.filter(
            doc_purchase=cls.purchase).first()
        # only manual rows have an edit page; rows written by documents are read-only
        cls.customer_payment = core_models.PaymentHistory.objects.create(
            customer=cls.customer, doc_order=cls.completed_order, amount=Decimal("0"),
            payment_type="payment", created_by=cls.user)
        cls.organization_payment = core_models.OrganizationPaymentHistory.objects.create(
            doc_purchase=cls.purchase, amount=Decimal("0"), payment_type="payment", created_by=cls.user)
        # a manual debt of a second customer, so the main customer's balance in the other tests is unchanged
        cls.customer2 = core_models.Customer.objects.create(
            first_name="Vali", last_name="Aliyev", created_by=cls.user)
        cls.manual_debt = create_manual_debt(
            customer=cls.customer2, amount=Decimal("15000.00"), debt_date=timezone.localdate(),
            note="Zaryadlovchi, 2-do'kon", user=cls.user)

    @classmethod
    def make_order(cls, quantity, paid_amount=Decimal("0"), warehouse=None, customer=None):
        order = doc_models.DocOrder.objects.create(
            customer=customer or cls.customer, paid_amount=paid_amount, payment_method="cash", created_by=cls.user)
        doc_models.DocOrderItem.objects.create(
            doc_order=order, product=warehouse or cls.warehouse1, quantity=quantity)
        order.calculate_total_sum()
        return order

    @staticmethod
    def complete(order):
        order.status = "completed"
        order.save()
        DocOrderService.complete_order(order)
        order.refresh_from_db()

    def setUp(self):
        self.client.force_login(self.user)
        # the sidebar badge count ("Telegram so'rovlar") is cached for 30 s: warm it, so the query budgets of the
        # pages do not depend on the test order or on how long the run takes
        from src.services.telegram_bot.linking import PENDING_COUNT_CACHE_KEY, pending_count

        cache.delete(PENDING_COUNT_CACHE_KEY)
        pending_count()

    def stock(self, warehouse):
        return doc_models.Warehouse.objects.get(pk=warehouse.pk).quantity

    def customer_debt(self, customer=None):
        return core_models.CustomerDebt.objects.get(customer=customer or self.customer).total_debt
