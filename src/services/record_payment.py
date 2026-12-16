from django.utils.translation import gettext
from django.core.exceptions import ValidationError
from django.db import transaction

from src.apps.core.forms.payments.customer import over_limit_message, payment_limit
from src.core.models import CONSTANTS, CustomerDebt, OrganizationDebt
from src.documents.models import DocOrder, DocPurchase
from src.services.telegram_bot import customer_notify


def get_locked_customer_debt(customer):
    return CustomerDebt.objects.select_for_update().filter(customer=customer).order_by("id").first()


@transaction.atomic
def record_customer_payment(payment, user):
    payment.created_by = user
    payment.payment_type = CONSTANTS.PAYMENT_TYPE.payment
    limit = payment_limit(payment.customer, payment.doc_order, payment.old_debt, lock=True)
    if payment.amount > limit:
        raise ValidationError(over_limit_message(limit))
    if payment.doc_order_id and not payment.old_debt:
        doc = DocOrder.objects.select_for_update().get(pk=payment.doc_order_id)
        doc.paid_amount += payment.amount
        doc.save()
    elif not payment.old_debt:
        raise ValidationError(gettext("To'lov qaysi buyurtma uchun ekanini tanlang yoki \"Eski qarz\"ni belgilang."))
    debt = get_locked_customer_debt(payment.customer)
    if debt is not None:
        debt.total_debt -= payment.amount
        debt.save()
    payment.save()
    customer_notify.on_payment(payment)


class PurchaseDebtMissing(ValidationError):
    pass


@transaction.atomic
def record_organization_payment(payment, user):
    payment.created_by = user
    payment.payment_type = CONSTANTS.PAYMENT_TYPE.payment
    debt = OrganizationDebt.objects.select_for_update().filter(doc_purchase_id=payment.doc_purchase_id).first()
    if debt is None:
        raise PurchaseDebtMissing(gettext("Bu xarid bo'yicha qarz topilmadi."))
    doc = DocPurchase.objects.select_for_update().get(pk=payment.doc_purchase_id)
    doc.paid_amount += payment.amount
    doc.save()
    debt.debt_amount -= payment.amount
    debt.save()
    payment.save()
