from django.utils.translation import gettext
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models


def _line_error(message, warehouse_id):
    """A completion error of one order line: views put it under that line's quantity."""
    error = ValidationError(message, code="order_line")
    error.warehouse_id = warehouse_id
    return error


class DocOrderService:
    @staticmethod
    @transaction.atomic
    def complete_order(order: doc_models.DocOrder):
        """
        Completes a sales order.

        Side effects:
        - Decreases warehouse quantities for sold items
        - Creates payment history entries
        - Creates/updates customer debt
        - Queues the waybill PDF for the customer's Telegram when he is linked to the bot

        This method is idempotent via the `DocOrder.is_completed` flag.
        """
        order = (
            doc_models.DocOrder.objects.select_for_update(of=("self",))
            .select_related("customer")
            .get(pk=order.pk)
        )

        if order.is_completed:
            return

        if not order.customer_id:
            error = ValidationError(gettext("Sotuvni yakunlash uchun haridorni tanlang."), code="customer")
            error.field = "customer"
            raise error

        items = order.items.select_related("product").all()

        warehouse_ids = [i.product_id for i in items]
        if any(wid is None for wid in warehouse_ids):
            raise ValidationError(gettext("Har bir qatorda mahsulot tanlangan bo'lishi kerak."))

        warehouses_by_id = {
            w.id: w
            for w in doc_models.Warehouse.objects.select_for_update().filter(id__in=warehouse_ids)
        }

        for item in items:
            warehouse = warehouses_by_id.get(item.product_id)
            if not warehouse:
                raise _line_error("Mahsulot omborda topilmadi.", item.product_id)

            current_quantity = Decimal(warehouse.quantity or 0)
            item_quantity = Decimal(item.quantity or 0)
            if item_quantity <= 0:
                raise _line_error("Miqdor 0 dan katta bo'lishi kerak.", warehouse.id)

            if current_quantity < item_quantity:
                raise _line_error(
                    f"Omborda yetarli emas: {warehouse.product.name}. "
                    f"Bor: {current_quantity.normalize():f}, so'ralgan: {item_quantity.normalize():f}.",
                    warehouse.id,
                )

            warehouse.quantity = current_quantity - item_quantity

        doc_models.Warehouse.objects.bulk_update(warehouses_by_id.values(), ["quantity"])

        total_sum = Decimal(order.total_sum or 0)
        paid_amount = Decimal(order.paid_amount or 0)
        if paid_amount > total_sum:
            raise ValidationError(gettext("To'langan summa buyurtma summasidan oshmasligi kerak."))
        debt = total_sum - paid_amount

        core_models.PaymentHistory.objects.create(
            doc_order=order,
            customer=order.customer,
            amount=paid_amount,
            payment_type=core_models.CONSTANTS.PAYMENT_TYPE.payment,
            source=core_models.CONSTANTS.PAYMENT_SOURCE.sale,
        )

        if debt > 0:
            core_models.PaymentHistory.objects.create(
                doc_order=order,
                customer=order.customer,
                amount=debt,
                payment_type=core_models.CONSTANTS.PAYMENT_TYPE.debt,
                source=core_models.CONSTANTS.PAYMENT_SOURCE.sale,
            )

            customer_debt = (
                core_models.CustomerDebt.objects.select_for_update()
                .filter(customer=order.customer)
                .order_by("id")
                .first()
            )
            if customer_debt:
                customer_debt.total_debt = Decimal(customer_debt.total_debt or 0) + debt
                customer_debt.save()
            else:
                core_models.CustomerDebt.objects.create(customer=order.customer, total_debt=debt)

        order.debt_amount = debt if debt > 0 else Decimal("0")
        order.is_completed = True
        order.completed_at = timezone.now()
        order.save()

        # the waybill PDF for the customer's Telegram: a queue row in this transaction (a rollback leaves none)
        from src.services.telegram_bot.customer_notify import on_sale_completed

        on_sale_completed(order)

