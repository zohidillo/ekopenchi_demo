from datetime import date, datetime, timedelta
from unittest import mock
from decimal import Decimal

from django.db.models import Sum
from django.test import TestCase
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models
from src.apps.tests.base import WebFixtureTestCase
from src.services.daily_summary import daily_summary, format_daily_report, format_sum


def local_dt(day, hour, minute=0):
    return timezone.make_aware(datetime(day.year, day.month, day.day, hour, minute))


class DailySummaryTests(WebFixtureTestCase):
    def sale(self, quantity, paid, method="cash", customer=None):
        order = self.make_order(quantity=quantity, paid_amount=Decimal(paid), customer=customer)
        doc_models.DocOrder.objects.filter(pk=order.pk).update(payment_method=method)
        order.refresh_from_db()
        self.complete(order)
        return order

    def pay_later(self, order, amount, old_debt=False):
        return core_models.PaymentHistory.objects.create(
            customer=order.customer, doc_order=None if old_debt else order, amount=Decimal(amount),
            payment_type="payment", old_debt=old_debt, source="manual")

    def test_daily_summary_matches_dashboard(self):
        order = self.sale(2, "5000")
        self.sale(1, "10000", method="card")
        self.pay_later(order, "1500")
        self.pay_later(order, "700", old_debt=True)
        summary = daily_summary(timezone.localdate())

        context = self.client.get("/home").context
        self.assertEqual(context["today_orders"], summary.orders_count)
        self.assertEqual(context["today_sold_sum"], f"{summary.sold_sum:,.2f}")
        self.assertEqual(context["today_paid_sum"], f"{summary.paid_total:,.2f}")

    def test_daily_summary_split(self):
        base = daily_summary(timezone.localdate())
        cash = self.sale(2, "5000")                 # 20 000, 5 000 cash, 15 000 on debt
        self.sale(1, "10000", method="card")        # 10 000 by card
        self.pay_later(cash, "1500")
        self.pay_later(cash, "700", old_debt=True)
        summary = daily_summary(timezone.localdate())

        self.assertEqual(summary.sold_sum - base.sold_sum, Decimal("30000"))
        self.assertEqual(summary.paid_cash_sum - base.paid_cash_sum, Decimal("5000"))
        self.assertEqual(summary.paid_card_sum - base.paid_card_sum, Decimal("10000"))
        self.assertEqual(summary.sold_on_debt_sum - base.sold_on_debt_sum, Decimal("15000"))
        self.assertEqual(summary.debt_collected_sum - base.debt_collected_sum, Decimal("2200"))
        self.assertEqual(summary.orders_count - base.orders_count, 2)

    def test_daily_summary_day_boundaries_tashkent(self):
        day = date(2026, 3, 10)
        late = self.sale(1, "10000")
        early = self.sale(2, "0")
        doc_models.DocOrder.objects.filter(pk=late.pk).update(completed_at=local_dt(day, 23, 59))
        doc_models.DocOrder.objects.filter(pk=early.pk).update(completed_at=local_dt(day + timedelta(days=1), 0, 1))
        core_models.PaymentHistory.objects.filter(doc_order=late).update(added_at=local_dt(day, 23, 59))
        core_models.PaymentHistory.objects.filter(doc_order=early).update(
            added_at=local_dt(day + timedelta(days=1), 0, 1))

        first, second = daily_summary(day), daily_summary(day + timedelta(days=1))

        self.assertEqual((first.orders_count, first.sold_sum, first.paid_cash_sum), (1, Decimal("10000"), Decimal("10000")))
        self.assertEqual((second.orders_count, second.sold_sum, second.sold_on_debt_sum),
                         (1, Decimal("20000"), Decimal("20000")))
        self.assertEqual(second.paid_cash_sum, Decimal("0"))

    def test_daily_summary_no_double_count_of_sale_payment(self):
        day = date(2026, 4, 1)
        order = self.sale(5, "50000")  # fully paid at the sale: paid_amount 50 000 and one "sale" payment row
        doc_models.DocOrder.objects.filter(pk=order.pk).update(completed_at=local_dt(day, 12))
        core_models.PaymentHistory.objects.filter(doc_order=order).update(added_at=local_dt(day, 12))

        summary = daily_summary(day)

        self.assertEqual(summary.sold_sum, Decimal("50000"))
        self.assertEqual(summary.paid_cash_sum, Decimal("50000"))
        self.assertEqual(summary.paid_total, Decimal("50000"))
        self.assertEqual(summary.debt_collected_sum, Decimal("0"))

    def test_daily_summary_debt_collected_only_manual(self):
        day = date(2026, 4, 2)
        order = self.sale(2, "0")
        rows = [
            self.pay_later(order, "3000"),
            self.pay_later(order, "2000", old_debt=True),
            core_models.PaymentHistory.objects.create(  # a return row is not income
                customer=order.customer, doc_order=order, amount=Decimal("999"), payment_type="payment",
                source="return"),
        ]
        core_models.PaymentHistory.objects.filter(pk__in=[r.pk for r in rows] + list(
            order.payments.values_list("pk", flat=True))).update(added_at=local_dt(day, 15))

        summary = daily_summary(day)

        self.assertEqual(summary.debt_collected_sum, Decimal("5000"))
        self.assertEqual(summary.paid_cash_sum + summary.paid_card_sum, Decimal("0"))

    def test_daily_summary_purchases(self):
        day = date(2026, 4, 3)
        self.assertIsNotNone(self.purchase.completed_at)  # set when the purchase was written to the warehouse
        doc_models.DocPurchase.objects.filter(pk=self.purchase.pk).update(
            added_at=local_dt(day - timedelta(days=3), 9), completed_at=local_dt(day, 9))
        pending = doc_models.DocPurchase.objects.create(supplier="Kutilmoqda", total_purchase_sum=Decimal("5"))
        doc_models.DocPurchase.objects.filter(pk=pending.pk).update(added_at=local_dt(day, 9), completed_at=None)

        self.assertEqual(daily_summary(day).purchased_sum, self.purchase.total_purchase_sum)

    def test_format_daily_report_zero_day(self):
        text = format_daily_report(daily_summary(date(2020, 1, 1)))

        self.assertEqual(text, "\n".join([
            "📊 Kunlik hisobot",
            "",
            "🛒 Sotib olindi: 0 so'm",
            "💵 Sotildi: 0 so'm (0 ta buyurtma)",
            "   • Naqd: 0 so'm",
            "   • Karta: 0 so'm",
            "   • Qarzga: 0 so'm",
            "✅ Qarz undirildi: 0 so'm",
            "↩️ Qaytarildi: 0 so'm (0 ta)",
            "   • Pul qaytarildi: 0 so'm",
            "   • Qarzdan ayirildi: 0 so'm",
            "",
            "📅 01.01.2020",
        ]))

    def test_format_daily_report_marks(self):
        summary = daily_summary(date(2020, 1, 1))
        self.assertIn("⏰ Kechikib yuborildi\n📅 01.01.2020", format_daily_report(summary, late=True))
        self.assertTrue(format_daily_report(summary, so_far=True).endswith("📅 01.01.2020 (hozirgacha)"))

    def test_format_sum(self):
        self.assertEqual(format_sum(Decimal("1250000.00")), "1 250 000")
        self.assertEqual(format_sum(Decimal("1250000.50")), "1 250 000.50")
        self.assertEqual(format_sum(None), "0")


class CompletedDateRuleTests(TestCase):
    """Every daily number goes by the completion moment: a draft of 22.09 22:00 completed on 23.09 10:00 is a sale of
    the 23rd (with its cash), and nothing on the 22nd."""
    D22, D23 = date(2026, 9, 22), date(2026, 9, 23)

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        from src.services.doc_order_service import DocOrderService

        cls.user = get_user_model().objects.create_superuser(username="boss", password="pass12345")
        category = core_models.ProductCategory.objects.create(name="Profil")
        measurement = core_models.ProductMeasurement.objects.create(name="dona")
        product = core_models.Product.objects.create(name="Rama", category=category, measurement=measurement)
        warehouse = doc_models.Warehouse.objects.create(product=product, quantity=100, sell_price=Decimal("10000"))
        customer = core_models.Customer.objects.create(first_name="Ali")

        with mock.patch("django.utils.timezone.now", return_value=local_dt(cls.D22, 22)):
            cls.order = doc_models.DocOrder.objects.create(customer=customer, payment_method="cash",
                                                           paid_amount=Decimal("500000"))
            doc_models.DocOrderItem.objects.create(doc_order=cls.order, product=warehouse, quantity=50)
            cls.order.calculate_total_sum()
        with mock.patch("django.utils.timezone.now", return_value=local_dt(cls.D23, 10)):
            cls.order.status = "completed"
            cls.order.save()
            DocOrderService.complete_order(cls.order)
        cls.order.refresh_from_db()

    def test_draft_completed_next_day_is_counted_on_completion_day(self):
        self.assertEqual(timezone.localtime(self.order.added_at).date(), self.D22)
        self.assertEqual(self.order.completed_at, local_dt(self.D23, 10))

        first, second = daily_summary(self.D22), daily_summary(self.D23)

        self.assertEqual((first.sold_sum, first.paid_cash_sum, first.orders_count), (Decimal("0"), Decimal("0"), 0))
        self.assertEqual((second.sold_sum, second.paid_cash_sum, second.orders_count),
                         (Decimal("500000"), Decimal("500000"), 1))
        self.assertEqual(second.sold_on_debt_sum, Decimal("0"))
        text = format_daily_report(second)
        self.assertIn("💵 Sotildi: 500 000 so'm (1 ta buyurtma)", text)
        self.assertIn("   • Naqd: 500 000 so'm", text)
        self.assertIn("💵 Sotildi: 0 so'm (0 ta buyurtma)", format_daily_report(first))

    def test_dashboard_today_follows_completion_date(self):
        self.client.force_login(self.user)
        with mock.patch("django.utils.timezone.now", return_value=local_dt(self.D22, 23, 30)):
            context = self.client.get("/home").context
        self.assertEqual((context["today_orders"], context["today_sold_sum"], context["today_paid_sum"]),
                         (0, "0.00", "0.00"))
        with mock.patch("django.utils.timezone.now", return_value=local_dt(self.D23, 10, 30)):
            response = self.client.get("/home")
        context = response.context
        self.assertEqual((context["today_orders"], context["today_sold_sum"], context["today_paid_sum"]),
                         (1, "500,000.00", "500,000.00"))
        self.assertContains(response, "/document/sales/list?status=completed&amp;completed_on=2026-09-23")

    def test_today_link_lists_orders_completed_that_day(self):
        self.client.force_login(self.user)
        found = self.client.get("/document/sales/list?status=completed&completed_on=2026-09-23")
        self.assertContains(found, self.order.waybill_number)
        missing = self.client.get("/document/sales/list?status=completed&completed_on=2026-09-22")
        self.assertNotContains(missing, self.order.waybill_number)

    def test_completed_purchase_gets_completed_at_when_written_to_warehouse(self):
        purchase = doc_models.DocPurchase.objects.create(supplier="Zavod")
        self.assertIsNone(purchase.completed_at)
        with mock.patch("django.utils.timezone.now", return_value=local_dt(self.D23, 15)):
            purchase.status = "completed"
            purchase.save()
        purchase.refresh_from_db()
        self.assertEqual(purchase.completed_at, local_dt(self.D23, 15))
        purchase.save()  # saving again does not move it
        purchase.refresh_from_db()
        self.assertEqual(purchase.completed_at, local_dt(self.D23, 15))

    def test_migration_backfill(self):
        import importlib
        from django.apps import apps

        migration = importlib.import_module("src.documents.migrations.0012_completed_at")
        with_row = doc_models.DocPurchase.objects.create(supplier="Qatorli", status="completed")
        without_row = doc_models.DocPurchase.objects.create(supplier="Qatorsiz", status="completed")
        draft = doc_models.DocPurchase.objects.create(supplier="Qoralama")
        row = core_models.OrganizationPaymentHistory.objects.create(
            doc_purchase=with_row, amount=Decimal("1"), payment_type="payment", source="purchase")
        core_models.OrganizationPaymentHistory.objects.filter(pk=row.pk).update(added_at=local_dt(self.D23, 11))
        doc_models.DocPurchase.objects.filter(pk=without_row.pk).update(added_at=local_dt(self.D22, 9))
        doc_models.DocOrder.objects.update(completed_at=None)
        doc_models.DocPurchase.objects.update(completed_at=None)

        migration.backfill_completed_at(apps, None)

        self.order.refresh_from_db()
        first_sale_row = core_models.PaymentHistory.objects.filter(doc_order=self.order, source="sale").earliest(
            "added_at")
        self.assertEqual(self.order.completed_at, first_sale_row.added_at)
        self.assertEqual(self.order.completed_at, local_dt(self.D23, 10))
        for purchase, expected in ((with_row, local_dt(self.D23, 11)), (without_row, local_dt(self.D22, 9)),
                                   (draft, None)):
            purchase.refresh_from_db()
            self.assertEqual(purchase.completed_at, expected, purchase.supplier)


class ReturnsInDailyNumbersTests(TestCase):
    """A completed return lowers the order's total and, with it, its debt_amount; the report gets a "Qaytarildi" row."""
    DAY = date(2026, 9, 23)

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model

        cls.user = get_user_model().objects.create_superuser(username="boss", password="pass12345")
        category = core_models.ProductCategory.objects.create(name="Profil")
        measurement = core_models.ProductMeasurement.objects.create(name="dona")
        product = core_models.Product.objects.create(name="Rom", category=category, measurement=measurement)
        cls.warehouse = doc_models.Warehouse.objects.create(product=product, quantity=100,
                                                            sell_price=Decimal("250000"))
        cls.customer = core_models.Customer.objects.create(first_name="Ali")

    def sale(self, quantity, paid, hour=9):
        from src.services.doc_order_service import DocOrderService

        with mock.patch("django.utils.timezone.now", return_value=local_dt(self.DAY, hour)):
            order = doc_models.DocOrder.objects.create(customer=self.customer, payment_method="cash",
                                                       paid_amount=Decimal(paid))
            doc_models.DocOrderItem.objects.create(doc_order=order, product=self.warehouse, quantity=quantity)
            order.calculate_total_sum()
            order.status = "completed"
            order.save()
            DocOrderService.complete_order(order)
        order.refresh_from_db()
        return order

    def give_back(self, order, quantity, created=None, completed=None):
        from src.services.order_return import complete_order_return

        with mock.patch("django.utils.timezone.now", return_value=created or local_dt(self.DAY, 12)):
            order_return = doc_models.DocOrderReturn.objects.create(doc_order=order, reason="Nuqson")
            doc_models.DocOrderReturnItem.objects.create(return_order=order_return, product=self.warehouse,
                                                         quantity=quantity)
        with mock.patch("django.utils.timezone.now", return_value=completed or local_dt(self.DAY, 12)):
            order_return = complete_order_return(order_return, self.user)
        order.refresh_from_db()
        return order_return

    def written_off(self, order):
        return core_models.PaymentHistory.objects.filter(doc_order=order, source="return").aggregate(
            total=Sum("amount"))["total"] or Decimal("0")

    def test_debt_sale_then_one_unit_returned(self):
        order = self.sale(4, "0")                      # 1 000 000 on debt
        order_return = self.give_back(order, 1)       # one unit: 250 000

        self.assertEqual((order.total_sum, order.debt_amount), (Decimal("750000"), Decimal("750000")))
        summary = daily_summary(self.DAY)
        self.assertEqual((summary.sold_sum, summary.sold_on_debt_sum), (Decimal("750000"), Decimal("750000")))
        self.assertEqual((summary.returns_sum, summary.returns_count), (Decimal("250000"), 1))
        self.assertEqual((summary.returns_refund_sum, summary.returns_debt_sum), (Decimal("0"), Decimal("250000")))
        self.assertEqual(summary.returns_debt_sum, self.written_off(order))
        self.assertEqual(order_return.completed_at, local_dt(self.DAY, 12))
        text = format_daily_report(summary)
        self.assertIn("💵 Sotildi: 750 000 so'm (1 ta buyurtma)", text)
        self.assertIn("   • Qarzga: 750 000 so'm", text)
        self.assertIn("↩️ Qaytarildi: 250 000 so'm (1 ta)\n   • Pul qaytarildi: 0 so'm\n"
                      "   • Qarzdan ayirildi: 250 000 so'm", text)

    def test_partly_paid_sale_return_bigger_than_debt(self):
        order = self.sale(4, "400000")                 # 1 000 000, 400 000 paid, 600 000 on debt
        self.give_back(order, 3)                       # 750 000 back: 600 000 off the debt, 150 000 paid out

        self.assertEqual((order.total_sum, order.debt_amount), (Decimal("250000"), Decimal("0")))
        summary = daily_summary(self.DAY)
        self.assertEqual(summary.sold_on_debt_sum, Decimal("0"))
        self.assertEqual((summary.returns_refund_sum, summary.returns_debt_sum), (Decimal("150000"), Decimal("600000")))
        self.assertEqual(summary.returns_debt_sum, self.written_off(order))

    def test_partly_paid_sale_small_return(self):
        order = self.sale(4, "400000")
        self.give_back(order, 1)
        self.assertEqual((order.total_sum, order.debt_amount), (Decimal("750000"), Decimal("350000")))

    def test_paid_sale_return(self):
        order = self.sale(4, "1000000")
        self.give_back(order, 1)
        self.assertEqual((order.total_sum, order.debt_amount), (Decimal("750000"), Decimal("0")))
        self.assertEqual(daily_summary(self.DAY).returns_refund_sum, Decimal("250000"))

    def test_two_returns_never_above_total(self):
        order = self.sale(4, "0")
        self.give_back(order, 1)
        self.give_back(order, 2)
        self.assertEqual((order.total_sum, order.debt_amount), (Decimal("250000"), Decimal("250000")))

    def test_order_without_sale_rows_uses_old_debt(self):
        order = self.sale(4, "400000")
        core_models.PaymentHistory.objects.filter(doc_order=order, source="sale").delete()  # completed by old code
        self.give_back(order, 1)
        self.assertEqual(order.debt_amount, Decimal("350000"))

    def test_return_drafted_yesterday_counts_on_completion_day(self):
        order = self.sale(4, "0")
        self.give_back(order, 1, created=local_dt(self.DAY - timedelta(days=1), 18), completed=local_dt(self.DAY, 11))
        self.assertEqual(daily_summary(self.DAY - timedelta(days=1)).returns_count, 0)
        self.assertEqual(daily_summary(self.DAY).returns_count, 1)

    def test_pending_return_is_not_counted(self):
        order = self.sale(4, "0")
        with mock.patch("django.utils.timezone.now", return_value=local_dt(self.DAY, 12)):
            doc_models.DocOrderReturn.objects.create(doc_order=order, reason="Qoralama", total_sum=Decimal("5"))
        self.assertEqual(daily_summary(self.DAY).returns_count, 0)

    def test_daily_summary_is_four_queries(self):
        with self.assertNumQueries(4):
            daily_summary(self.DAY)

    def test_dashboard_today_returns(self):
        order = self.sale(4, "0")
        self.give_back(order, 1)
        self.client.force_login(self.user)
        with mock.patch("django.utils.timezone.now", return_value=local_dt(self.DAY, 18)):
            response = self.client.get("/home")
        self.assertEqual((response.context["today_returns_sum"], response.context["today_returns_count"],
                          response.context["today_returns_refund_sum"]), ("250,000.00", 1, "0.00"))
        self.assertContains(response, "Bugun qaytarildi")

    def test_migration_recalculates_debt_after_returns(self):
        import importlib
        from django.apps import apps

        migration = importlib.import_module("src.documents.migrations.0013_returns_completed_at_and_debt")
        stale = self.sale(4, "0")
        order_return = self.give_back(stale, 1)
        no_rows = self.sale(4, "0")
        self.give_back(no_rows, 1)
        core_models.PaymentHistory.objects.filter(doc_order=no_rows, source="sale").delete()
        untouched = self.sale(2, "0")
        # the state an old return left behind: the old debt and no completion time
        doc_models.DocOrder.objects.filter(pk__in=[stale.pk, no_rows.pk]).update(debt_amount=Decimal("1000000"))
        doc_models.DocOrderReturn.objects.update(completed_at=None)
        doc_models.DocOrderReturn.objects.filter(pk=order_return.pk).update(updated_at=local_dt(self.DAY, 13))

        migration.backfill(apps, None)

        for order, debt in ((stale, "750000"), (no_rows, "750000"), (untouched, "500000")):
            order.refresh_from_db()
            self.assertEqual(order.debt_amount, Decimal(debt), order.pk)
        order_return.refresh_from_db()
        self.assertEqual(order_return.completed_at, local_dt(self.DAY, 13))
        self.assertFalse(doc_models.DocOrderReturn.objects.filter(returned=True, completed_at__isnull=True).exists())


# ---------------- Phase 5: daily report deliveries ----------------

from datetime import time  # noqa: E402

from django.test import TestCase, override_settings  # noqa: E402

from src.services.telegram_bot import daily_report as dr  # noqa: E402
from src.services.telegram_bot.api import Result  # noqa: E402

Delivery = core_models.DailyReportDelivery
OK = Result(True, "ok")


def fail(kind, message="xato", retry_after=None):
    return Result(False, kind, message, retry_after)


class FakeAPI:
    """Records send_message calls; `answers` maps chat_id -> Result (or a list of Results, used in turn)."""

    def __init__(self, answers=None, default=OK):
        self.answers = answers or {}
        self.default = default
        self.sent = []

    def send_message(self, chat_id, text, reply_markup=None):
        self.sent.append((chat_id, text))
        answer = self.answers.get(chat_id, self.default)
        if isinstance(answer, list):
            return answer.pop(0) if answer else self.default
        return answer


def at(day, hour, minute=0):
    return local_dt(day, hour, minute)


@override_settings(DAILY_REPORT_TIME="23:00", DAILY_REPORT_CATCHUP_DAYS=7)
class DailyReportDeliveryTests(TestCase):
    DAY = date(2026, 9, 20)

    def setUp(self):
        long_ago = at(date(2026, 1, 1), 9)
        state = core_models.TelegramBotState.load()
        core_models.TelegramBotState.objects.filter(pk=state.pk).update(added_at=long_ago)
        self.ega = self.recipient("Ega", 101, long_ago)
        self.sherik = self.recipient("Sherik", 102, long_ago)
        self.kassir = self.recipient("Kassir", 103, long_ago)

    def recipient(self, name, chat_id, added_at, active=True):
        r = core_models.TelegramRecipient.objects.create(name=name, chat_id=chat_id, is_active=active)
        core_models.TelegramRecipient.objects.filter(pk=r.pk).update(added_at=added_at)
        r.refresh_from_db()
        return r

    def cycle(self, api, now):
        """ensure + send until nothing is left (a real cycle sends at most BATCH_SIZE rows)."""
        dr.ensure_deliveries(now)
        total = dr.SendOutcome()
        while True:
            outcome = dr.send_pending(api, now)
            total.sent += outcome.sent
            total.failed += outcome.failed
            total.stopped_by = outcome.stopped_by
            if outcome.stopped_by or not (outcome.sent or outcome.failed):
                return total

    def rows(self, **filters):
        return Delivery.objects.filter(**filters)

    def test_report_before_23_is_not_created(self):
        dr.ensure_deliveries(at(self.DAY, 22, 59))
        self.assertFalse(self.rows(report_date=self.DAY).exists())
        dr.ensure_deliveries(at(self.DAY, 23, 0))
        self.assertEqual(self.rows(report_date=self.DAY).count(), 3)

    def test_report_sent_to_all_active_recipients(self):
        self.rows().delete()
        api = FakeAPI()
        now = at(self.DAY, 23, 1)
        Delivery.objects.all().delete()
        with mock.patch.object(dr, "due_dates", return_value=[self.DAY]):
            outcome = self.cycle(api, now)
        self.assertEqual(outcome.sent, 3)
        self.assertEqual(sorted(chat for chat, _ in api.sent), [101, 102, 103])
        text = api.sent[0][1]
        self.assertTrue(text.startswith("📊 Kunlik hisobot"))
        self.assertTrue(text.endswith("📅 20.09.2026"))
        self.assertNotIn("Kechikib", text)
        self.assertEqual(self.rows(status="sent").count(), 3)
        self.ega.refresh_from_db()
        self.assertEqual(self.ega.last_ok_at, now)

    def test_blocked_recipient_does_not_stop_others(self):
        api = FakeAPI({102: fail("blocked", "Qabul qiluvchi botni bloklagan yoki unga /start yozmagan."),
                       103: fail("chat_not_found", "Bunday Telegram ID topilmadi")})
        with mock.patch.object(dr, "due_dates", return_value=[self.DAY]):
            outcome = self.cycle(api, at(self.DAY, 23, 1))
            self.assertEqual((outcome.sent, outcome.failed), (1, 2))
            self.assertEqual(self.rows(recipient=self.ega).get().status, "sent")
            blocked = self.rows(recipient=self.sherik).get()
            self.assertEqual(blocked.status, "failed")
            self.assertIn("bloklagan", blocked.last_error)
            self.sherik.refresh_from_db()
            self.assertIn("bloklagan", self.sherik.last_error)
            self.assertIsNotNone(self.sherik.last_error_at)
            # failed rows are never retried
            api.sent.clear()
            self.cycle(api, at(self.DAY, 23, 5))
            self.assertEqual(api.sent, [])

    def test_report_retried_after_network_error(self):
        api = FakeAPI(default=fail("network", "Internet yo'q"))
        with mock.patch.object(dr, "due_dates", return_value=[self.DAY]):
            outcome = self.cycle(api, at(self.DAY, 23, 1))
            self.assertEqual(outcome.stopped_by.kind, "network")
            self.assertEqual(len(api.sent), 1)  # stopped after the first failure: no hammering while offline
            self.assertEqual(self.rows(status="pending").count(), 3)
            self.assertEqual(self.rows(attempts=1).count(), 1)

            api.default = OK
            outcome = self.cycle(api, at(self.DAY + timedelta(days=1), 8))
        self.assertEqual(outcome.sent, 3)
        self.assertTrue(all("⏰ Kechikib yuborildi" in text for _, text in api.sent[1:]))

    def test_too_many_keeps_pending_with_retry_after(self):
        api = FakeAPI(default=fail("too_many", "kutish", retry_after=17))
        with mock.patch.object(dr, "due_dates", return_value=[self.DAY]):
            outcome = self.cycle(api, at(self.DAY, 23, 1))
        self.assertEqual(outcome.stopped_by.retry_after, 17)
        self.assertEqual(self.rows(status="pending").count(), 3)

    def test_batch_size_per_cycle(self):
        outcome = dr.send_pending(FakeAPI(), at(self.DAY, 9)) if dr.ensure_deliveries(at(self.DAY, 9)) else None
        self.assertEqual(outcome.sent, dr.BATCH_SIZE)

    def test_report_not_duplicated_on_second_cycle(self):
        api = FakeAPI()
        now = at(self.DAY, 23, 1)
        self.cycle(api, now)
        first = len(api.sent)
        self.cycle(api, now + timedelta(minutes=1))
        self.cycle(api, now + timedelta(minutes=2))
        self.assertEqual(len(api.sent), first)
        self.assertEqual(self.rows(report_date=self.DAY).count(), 3)

    def test_catch_up_after_power_off_sends_missed_days_with_late_mark(self):
        api = FakeAPI()
        last_run = at(self.DAY - timedelta(days=3), 23, 1)
        self.cycle(api, last_run)
        api.sent.clear()
        morning = at(self.DAY, 8, 30)  # off for three nights, switched on in the morning
        outcome = self.cycle(api, morning)
        self.assertEqual(outcome.sent, 6)  # 18 and 19 x 3 recipients (17 was sent before, today not yet)
        dates = [text.splitlines()[-1] for chat, text in api.sent if chat == 101]
        self.assertEqual(dates, ["📅 18.09.2026", "📅 19.09.2026"])  # oldest first
        self.assertTrue(all("⏰ Kechikib yuborildi" in text for _, text in api.sent))
        api.sent.clear()
        self.cycle(api, at(self.DAY, 23, 0))  # today's at 23:00 as usual, not late
        self.assertEqual(len(api.sent), 3)
        self.assertTrue(all("Kechikib" not in text and text.endswith("20.09.2026") for _, text in api.sent))

    def test_catch_up_window_limit(self):
        api = FakeAPI()
        outcome = self.cycle(api, at(self.DAY, 9))  # after ten days off
        self.assertEqual(outcome.sent, 7 * 3)
        dates = sorted(set(self.rows().values_list("report_date", flat=True)))
        self.assertEqual(dates[0], self.DAY - timedelta(days=7))
        self.assertEqual(dates[-1], self.DAY - timedelta(days=1))

    def test_first_start_and_new_recipient_get_no_old_reports(self):
        core_models.TelegramBotState.objects.update(added_at=at(self.DAY, 10))
        dr.ensure_deliveries(at(self.DAY + timedelta(days=1), 9))
        self.assertEqual(set(self.rows().values_list("report_date", flat=True)), {self.DAY})

    def test_inactive_recipient_is_skipped(self):
        self.kassir.is_active = False
        self.kassir.save()
        api = FakeAPI()
        with mock.patch.object(dr, "due_dates", return_value=[self.DAY]):
            self.cycle(api, at(self.DAY, 23, 1))
        self.assertEqual(sorted(c for c, _ in api.sent), [101, 102])
        self.assertFalse(self.rows(recipient=self.kassir).exists())

    def test_recipient_switched_off_after_row_was_created(self):
        with mock.patch.object(dr, "due_dates", return_value=[self.DAY]):
            dr.ensure_deliveries(at(self.DAY, 23, 1))
            core_models.TelegramRecipient.objects.filter(pk=self.kassir.pk).update(is_active=False)
            dr.send_pending(FakeAPI(), at(self.DAY, 23, 2))
        row = self.rows(recipient=self.kassir).get()
        self.assertEqual((row.status, row.last_error), ("failed", dr.RECIPIENT_REMOVED))

    def test_new_recipient_added_after_23_gets_todays_report(self):
        api = FakeAPI()
        self.cycle(api, at(self.DAY, 23, 1))
        yangi = self.recipient("Yangi", 104, at(self.DAY, 23, 30))
        api.sent.clear()
        self.cycle(api, at(self.DAY, 23, 31))
        self.assertEqual([c for c, _ in api.sent], [104])
        self.assertEqual(self.rows(recipient=yangi).get().report_date, self.DAY)

    def test_send_now_before_23_is_sent_again_as_full_day_report(self):
        api = FakeAPI()
        self.cycle(api, at(self.DAY - timedelta(days=1), 23, 30))
        api.sent.clear()
        self.assertEqual(dr.mark_today_pending(at(self.DAY, 15)), 3)
        dr.send_pending(api, at(self.DAY, 15, 1))
        self.assertTrue(all(text.endswith("(hozirgacha)") for _, text in api.sent))
        api.sent.clear()
        self.cycle(api, at(self.DAY, 23, 0))
        self.assertEqual(len(api.sent), 3)
        self.assertTrue(all(text.endswith("📅 20.09.2026") for _, text in api.sent))

    def test_report_uses_data_of_its_own_day(self):
        purchase = doc_models.DocPurchase.objects.create(supplier="Z", status="completed",
                                                         total_purchase_sum=Decimal("5880000"))
        doc_models.DocPurchase.objects.filter(pk=purchase.pk).update(
            completed_at=at(self.DAY, 10), total_purchase_sum=Decimal("5880000"))
        api = FakeAPI()
        with mock.patch.object(dr, "due_dates", return_value=[self.DAY]):
            self.cycle(api, at(self.DAY + timedelta(days=2), 9))
        self.assertIn("🛒 Sotib olindi: 5 880 000 so'm", api.sent[0][1])

    def test_bad_report_time_setting_falls_back(self):
        with override_settings(DAILY_REPORT_TIME="soat 11"):
            self.assertEqual(dr.report_time(), time(23, 0))
        with override_settings(DAILY_REPORT_TIME="21:30"):
            self.assertEqual(dr.report_time(), time(21, 30))
