from django.db import transaction
from rest_framework.exceptions import ValidationError

from src.core.models import CONSTANTS, Customer, PaymentHistory
from src.documents.models import DocOrder
from src.mobile_api.debts.models import CustomerDebtPayment, DebtAdjustment, DebtPaymentAllocation
from src.mobile_api.debts.services import ensure_customer_debt


class PortfolioDebtService:
    """Use the shared CRM balances and ledger while preserving mobile FIFO and payment IDs."""

    @staticmethod
    @transaction.atomic
    def create_payment(*, customer_id, amount, user):
        if not Customer.objects.filter(pk=customer_id).exists():
            raise ValidationError({"customer_id": ["Customer not found."]})

        # The CRM also locks the order before the customer debt. Lock by primary key
        # consistently for multi-order writes, then apply payments oldest first.
        orders = list(DocOrder.objects.select_for_update().filter(
            customer_id=customer_id, is_completed=True,
        ).order_by("pk"))
        debt = ensure_customer_debt(customer_id)
        if debt.total_debt <= 0:
            raise ValidationError({"amount": ["Customer has no debt to pay."]})

        open_orders = sorted(
            (order for order in orders if order.remaining_balance > 0),
            key=lambda order: (order.added_at, order.pk),
        )
        applied = min(amount, debt.total_debt)
        if open_orders:
            applied = min(applied, sum(order.remaining_balance for order in open_orders))

        ledger = PaymentHistory.objects.create(
            customer_id=customer_id, amount=applied, old_debt=not open_orders,
            payment_type=CONSTANTS.PAYMENT_TYPE.payment, created_by=user,
        )
        payment = CustomerDebtPayment.objects.create(
            customer_id=customer_id, amount=applied, created_by=user, ledger_entry=ledger,
        )
        remaining = applied
        allocations = []
        for order in open_orders:
            part = min(order.remaining_balance, remaining)
            order.paid_amount = (order.paid_amount or 0) + part
            order.save(update_fields=["paid_amount", "payment_status"])
            allocations.append(DebtPaymentAllocation(payment=payment, order=order, amount=part))
            remaining -= part
            if remaining == 0:
                break
        DebtPaymentAllocation.objects.bulk_create(allocations)
        debt.total_debt -= applied
        debt.save(update_fields=["total_debt"])

    @staticmethod
    @transaction.atomic
    def delete_payment(*, payment_id):
        # IDs exposed by the demo history already belong to the CRM ledger.
        payment = CustomerDebtPayment.objects.select_for_update().filter(ledger_entry_id=payment_id).first()
        if payment is None:
            raise ValidationError({"payment_id": ["Payment not found."]})

        allocations = dict(payment.allocations.values_list("order_id", "amount"))
        orders = list(DocOrder.objects.select_for_update().filter(pk__in=allocations).order_by("pk"))
        debt = ensure_customer_debt(payment.customer_id)
        for order in orders:
            amount = allocations[order.pk]
            if (order.paid_amount or 0) < amount:
                raise ValidationError({"detail": "Cannot rollback this payment with current orders state."})
            order.paid_amount -= amount
            order.save(update_fields=["paid_amount", "payment_status"])

        debt.total_debt += payment.amount
        debt.save(update_fields=["total_debt"])
        payment.ledger_entry.delete()

    @staticmethod
    @transaction.atomic
    def create_adjustment(*, customer_id, amount, comment, user):
        if not Customer.objects.filter(pk=customer_id).exists():
            raise ValidationError({"customer_id": ["Customer not found."]})
        if amount < 0:
            raise ValidationError({"amount": ["total_debt cannot be negative."]})

        debt = ensure_customer_debt(customer_id)
        difference = amount - debt.total_debt
        if not difference:
            raise ValidationError({"amount": ["No change in debt."]})
        DebtAdjustment.objects.create(
            customer_id=customer_id, amount=difference, comment=comment.strip(), created_by=user,
        )
        debt.total_debt = amount
        debt.save(update_fields=["total_debt"])
