from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from rest_framework.exceptions import ValidationError

import src.core.models as core_models
import src.documents.models as doc_models

TWO_PLACES = Decimal("0.01")


def quantize_amount(value: Decimal) -> Decimal:
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def calc_total(items: list[dict]) -> Decimal:
    total = Decimal("0")
    for item in items:
        total += Decimal(item["quantity"]) * Decimal(item["price"])
    return quantize_amount(total)


def calc_debt(total: Decimal, paid_amount: Decimal) -> Decimal:
    total = Decimal(total)
    paid_amount = Decimal(paid_amount)
    debt = total - paid_amount
    return quantize_amount(debt) if debt > 0 else Decimal("0.00")


@dataclass(frozen=True)
class MobileOrderItemInput:
    product_id: int
    quantity: Decimal


class MobileOrderService:
    @staticmethod
    def _ensure_customer_exists(customer_id: int):
        if not core_models.Customer.objects.filter(pk=customer_id).exists():
            raise ValidationError({"customer_id": ["Customer not found."]})

    @staticmethod
    def _get_warehouses_by_product_id(product_ids: list[int]) -> dict[int, doc_models.Warehouse]:
        qs = (
            doc_models.Warehouse.objects.select_related("product", "category")
            .filter(product_id__in=product_ids)
            .order_by("id")
        )
        warehouses_by_product_id: dict[int, doc_models.Warehouse] = {}
        for w in qs:
            if w.product_id in warehouses_by_product_id:
                raise ValidationError(
                    {"items": [f"Multiple warehouse rows found for product_id={w.product_id}."]}
                )
            warehouses_by_product_id[w.product_id] = w

        missing = [pid for pid in product_ids if pid not in warehouses_by_product_id]
        if missing:
            raise ValidationError({"items": [f"Warehouse not found for product_id(s): {missing}."]})

        return warehouses_by_product_id

    @staticmethod
    @transaction.atomic
    def create_order(*, user, customer_id: int, items: list[MobileOrderItemInput], paid_amount: Decimal):
        MobileOrderService._ensure_customer_exists(customer_id)

        product_ids = [i.product_id for i in items]
        warehouses_by_product_id = MobileOrderService._get_warehouses_by_product_id(product_ids)

        total_amount = Decimal("0")

        for item in items:
            warehouse = warehouses_by_product_id[item.product_id]
            price = Decimal(warehouse.sell_price)

            total_amount += item.quantity * price

        total_amount = quantize_amount(total_amount)
        paid_amount = quantize_amount(paid_amount)
        debt_amount = calc_debt(total_amount, paid_amount)

        order = doc_models.DocOrder(
            customer_id=customer_id,
            paid_amount=paid_amount,
            total_sum=total_amount,
            debt_amount=debt_amount,
            created_by=user,
            modified_by=user,
        )
        if paid_amount >= total_amount:
            order.payment_status = "paid"
        order.save()

        order_items: list[doc_models.DocOrderItem] = []
        for item in items:
            warehouse = warehouses_by_product_id[item.product_id]
            price = Decimal(warehouse.sell_price)
            order_items.append(
                doc_models.DocOrderItem(
                    doc_order=order,
                    category=warehouse.category,
                    product=warehouse,
                    quantity=item.quantity,
                    sale_price=quantize_amount(price),
                    sale_sum=quantize_amount(item.quantity * price),
                    created_by=user,
                    modified_by=user,
                )
            )
        doc_models.DocOrderItem.objects.bulk_create(order_items)

        return order

    @staticmethod
    @transaction.atomic
    def update_order(
            *,
            user,
            order_id: int,
            customer_id: int,
            items: list[MobileOrderItemInput],
            paid_amount: Decimal,
    ):
        MobileOrderService._ensure_customer_exists(customer_id)

        order = (
            doc_models.DocOrder.objects.select_for_update()
            .prefetch_related("items")
            .get(pk=order_id)
        )

        # ❗ FAQL pending update bo‘ladi
        if order.status == core_models.CONSTANTS.DOC_ORDER_STATUS.completed:
            raise ValidationError({"detail": "Completed orderni o‘zgartirib bo‘lmaydi"})

        product_ids = [i.product_id for i in items]
        warehouses = MobileOrderService._get_warehouses_by_product_id(product_ids)

        # 🔥 TOTAL hisoblash
        total = Decimal("0")
        for item in items:
            w = warehouses[item.product_id]
            price = Decimal(w.sell_price)
            total += item.quantity * price

        total = quantize_amount(total)
        paid = quantize_amount(paid_amount)

        # 🔥 eski itemlarni o‘chiramiz
        order.items.all().delete()

        # 🔥 orderni yangilaymiz
        order.customer_id = customer_id
        order.total_sum = total
        order.paid_amount = paid
        order.debt_amount = calc_debt(total, paid)  # ❗ faqat hisob, DB effect yo‘q
        order.modified_by = user

        if paid >= total:
            order.payment_status = "paid"
        elif paid == 0:
            order.payment_status = "debt"
        else:
            order.payment_status = "partial_paid"

        order.save()

        # 🔥 yangi itemlar
        new_items = []
        for item in items:
            w = warehouses[item.product_id]
            price = Decimal(w.sell_price)

            new_items.append(
                doc_models.DocOrderItem(
                    doc_order=order,
                    category=w.category,
                    product=w,
                    quantity=item.quantity,
                    sale_price=quantize_amount(price),
                    sale_sum=quantize_amount(item.quantity * price),
                    created_by=user,
                    modified_by=user,
                )
            )

        doc_models.DocOrderItem.objects.bulk_create(new_items)

        return order

    @staticmethod
    @transaction.atomic
    def delete_order(*, order_id: int):
        order = (
            doc_models.DocOrder.objects.select_for_update()
            .get(pk=order_id)
        )

        # Completed order already changed stock, debt and payment history: it cannot simply disappear
        if order.is_completed or order.status == core_models.CONSTANTS.DOC_ORDER_STATUS.completed:
            raise ValidationError({"detail": "Completed orderni o‘chirib bo‘lmaydi"})

        order.delete()
