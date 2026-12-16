"""Fictional ERP catalog and transactions for seed_demo."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from random import Random

from django.utils import timezone, translation

from src.core.demo_auth import DEMO_ROLES
from src.core import models as core
from src.documents import models as docs
from src.services.doc_order_service import DocOrderService
from src.services.manual_debt import create_manual_debt
from src.services.order_return import complete_order_return
from src.services.record_payment import record_customer_payment, record_organization_payment
from src.services.waybill import ensure_waybill_pdf


VERSION = 1
PASSWORDS = {"demo-admin": "EkopenDemoAdmin!", "demo-operator": "EkopenDemoOperator!"}
MONEY = Decimal("0.01")
CATALOG = (
    ("PVX asosiy profillari", "metr", 48000, (
        "Rom 58 mm oq", "Tavaqa 58 mm oq", "Impost 58 mm oq", "Rom 70 mm oq", "Tavaqa 70 mm oq",
        "Impost 70 mm oq", "Rom 70 mm antrasit", "Tavaqa 70 mm antrasit", "Rom 76 mm oq", "Impost 76 mm oq")),
    ("Alyuminiy profillar", "metr", 65000, (
        "Sovuq rom 45 mm", "Sovuq tavaqa 45 mm", "Termo rom 65 mm", "Termo tavaqa 65 mm", "Impost 65 mm",
        "Surilma rels 2 yo‘l", "Surilma rels 3 yo‘l", "Ostona 30 mm", "U-burchak 25×25", "Fasad ustuni 50 mm")),
    ("Mustahkamlash profillari", "metr", 20000, (
        "Po‘lat U 25×20", "Po‘lat U 30×20", "Po‘lat U 35×25", "Po‘lat G 28×18", "Po‘lat G 32×25",
        "Yopiq profil 20×20", "Yopiq profil 25×25", "Yopiq profil 30×30", "Yopiq profil 40×20", "Yopiq profil 40×40")),
    ("Shisha va shisha paketlar", "m²", 120000, (
        "Float 4 mm", "Float 6 mm", "Mat 4 mm", "Bronza 4 mm", "Low-E 4 mm", "Paket 4-16-4",
        "Paket 4-12-4-12-4", "Paket 6-16-4", "Triplex 3+3", "Toblangan 8 mm")),
    ("Deraza furniturasi", "dona", 33500, (
        "Tutqich oq", "Tutqich antrasit", "Bolalar qulfi", "Pastki ilgak", "Yuqori ilgak", "Qaychi 500 mm",
        "Qaychi 800 mm", "Burchak uzatgich", "Javob plastinasi", "Mikroshamollatish to‘plami")),
    ("Eshik furniturasi", "dona", 44000, (
        "Tutqich 92 mm oq", "Tutqich 92 mm qora", "Silindr 70 mm", "Silindr 80 mm", "Silindr 90 mm",
        "Uch nuqtali qulf", "Rulonli qulf", "Kuchaytirilgan ilgak", "Mexanik yopgich", "Magnit ushlagich")),
    ("Zichlagich va cho‘tkalar", "metr", 3800, (
        "EPDM rom qora", "EPDM rom kulrang", "EPDM tavaqa qora", "EPDM tavaqa kulrang", "Shisha zichlagich 4 mm",
        "Shisha zichlagich 6 mm", "Cho‘tka 5×5 mm", "Cho‘tka 7×7 mm", "Universal lenta 10 mm", "Universal lenta 15 mm")),
    ("Tokcha va tashqi suvqaytargich", "metr", 26000, (
        "Tokcha oq 150 mm", "Tokcha oq 200 mm", "Tokcha oq 250 mm", "Tokcha oq 300 mm", "Tokcha eman 250 mm",
        "Tokcha antrasit 250 mm", "Suvqaytargich oq 120 mm", "Suvqaytargich oq 160 mm", "Suvqaytargich 200 mm", "Galvanizli tokcha 300 mm")),
    ("Montaj sarf materiallari", "dona", 7000, (
        "Vint 4,2×16 (100 dona)", "Vint 4,2×25 (100 dona)", "Vint 4,8×35 (100 dona)", "Anker 10×72",
        "Anker 10×92", "Anker plastinasi", "Montaj klinlari", "Shisha tagligi 3 mm", "Shisha tagligi 5 mm", "Ulovchi adapter")),
    ("Ko‘pik va germetik", "dona", 27000, (
        "Montaj ko‘pigi 500 ml", "Montaj ko‘pigi 750 ml", "Qishki ko‘pik 750 ml", "Ko‘pik tozalagich 500 ml",
        "Oq silikon 280 ml", "Shaffof silikon 280 ml", "Kulrang silikon 280 ml", "Akril oq 300 ml",
        "Butill lenta 50 mm", "Bug‘ izolyatsiyasi 75 mm")),
    ("Moskito to‘rlari", "dona", 12000, (
        "Ramka profili oq", "Ramka profili jigarrang", "Burchak oq", "Burchak qora", "To‘r 1,2×2 m",
        "To‘r 1,5×2 m", "Mustahkam to‘r 1×2 m", "Prujinali ilgak", "Tutqich juftligi", "Zichlovchi shnur 5 m")),
    ("Sendvich va qoplama panellari", "m²", 82000, (
        "Sendvich oq 10 mm", "Sendvich oq 20 mm", "Sendvich oq 24 mm", "Sendvich antrasit 24 mm",
        "Sendvich eman 24 mm", "PVX dekor oq 8 mm", "PVX dekor kulrang 8 mm", "Kompozit 3 mm",
        "Kompozit 4 mm", "Polikarbonat 6 mm")),
)
CLIENT_PREFIXES = ("Oq rom", "Moviy chiziq", "Sokin hovli", "Yangi qavat", "Shinam xona", "Baland fasad",
                   "Sof makon", "Ko‘k ravoq", "Mustahkam rom", "Chorbog‘")
CLIENT_KINDS = ("Ustaxona", "Loyiha", "Montaj", "Ta’mir", "Savdo")
SUPPLIER_KINDS = ("Profil", "Shisha", "Metall", "Furnitura", "Montaj", "Kompozit")
LOW_STOCK_MODELS = {"Impost 76 mm oq", "Fasad ustuni 50 mm", "Yopiq profil 40×40", "Toblangan 8 mm"}


def create_users():
    users = {}
    for username, role in DEMO_ROLES.items():
        first, last = ("Demo", "Administrator") if role == core.CONSTANTS.ROLE.admin else ("Demo", "Operator")
        users[role] = core.CustomUser.objects.create_user(
            username, password=PASSWORDS[username], first_name=first, last_name=last, role=role
        )
    return users


def create_catalog(user):
    products, costs = [], {}
    unit_names = sorted({row[1] for row in CATALOG})
    units = {name: core.ProductMeasurement.objects.create(name=name, created_by=user) for name in unit_names}
    for category_name, unit, base, names in CATALOG:
        category = core.ProductCategory.objects.create(name=category_name, created_by=user)
        for idx, name in enumerate(names):
            product = core.Product.objects.create(
                name=name, category=category, measurement=units[unit], created_by=user
            )
            costs[product.pk] = Decimal(base + idx * (base // 20))
            products.append(product)
    return products, costs


def at_day(day, hour):
    return timezone.make_aware(datetime.combine(day, time(hour)))


def purchase(products, costs, position, day, user, random):
    supplier = f"Demo {SUPPLIER_KINDS[position % 6]} · {(position % 24) + 1:02}"
    doc = docs.DocPurchase.objects.create(supplier=supplier, created_by=user)
    lines = []
    quantity_range = (90, 145) if position < 20 else (35, 80)
    for product in products:
        stock = Decimal(4 if product.name in LOW_STOCK_MODELS else random.randint(*quantity_range))
        price = costs[product.pk]
        lines.append(docs.DocPurchaseItem.objects.create(
            doc_purchase=doc, product=product, quantity=stock, purchase_price=price, created_by=user
        ))
    doc.calculate_total()
    doc.paid_amount = (doc.total_purchase_sum * (Decimal(".45") if position % 4 == 0 else Decimal("1"))).quantize(MONEY)
    doc.status = "completed"
    doc.save()
    stamp = at_day(day, 8)
    docs.DocPurchase.objects.filter(pk=doc.pk).update(added_at=stamp, completed_at=stamp)
    doc.items.update(added_at=stamp)
    doc.organization_payment_history.update(added_at=stamp)
    return doc, lines


def sale(warehouse, customers, user, idx, day, random):
    customer = customers[idx % len(customers)]
    order = docs.DocOrder.objects.create(
        customer=customer, created_by=user, payment_method="card" if idx % 5 in (0, 1) else "cash"
    )
    lines = [
        docs.DocOrderItem.objects.create(doc_order=order, product=row, quantity=random.randint(2, 8), created_by=user)
        for row in random.sample(warehouse, random.randint(2, 5))
    ]
    order.calculate_total_sum()
    pending = idx % 41 == 0
    if not pending:
        fraction = (Decimal("0"), Decimal(".35"), Decimal(".68"), Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1"))[idx % 7]
        order.paid_amount = (order.total_sum * fraction).quantize(MONEY)
        order.due_date = day + timedelta(days=(14, 21, 30)[idx % 3]) if fraction < 1 else None
        order.status = "completed"
        order.save()
        DocOrderService.complete_order(order)
        order.refresh_from_db()
    stamp = at_day(day, 9 + idx % 8)
    docs.DocOrder.objects.filter(pk=order.pk).update(added_at=stamp, completed_at=None if pending else stamp)
    order.items.update(added_at=stamp)
    order.payments.update(added_at=stamp)
    return order, lines


def sale_return(order, line, day, user):
    record = docs.DocOrderReturn.objects.create(doc_order=order, reason="Demo · buyurtma o‘lchami o‘zgardi", created_by=user)
    docs.DocOrderReturnItem.objects.create(return_order=record, product=line.product, quantity=Decimal("1"), created_by=user)
    complete_order_return(record, user=user)
    stamp = at_day(day, 16)
    docs.DocOrderReturn.objects.filter(pk=record.pk).update(added_at=stamp, completed_at=stamp)
    record.items.update(added_at=stamp)
    order.payments.filter(source=core.CONSTANTS.PAYMENT_SOURCE.return_).update(added_at=stamp)


def purchase_return(doc, line, day, user):
    record = docs.DocPurchaseReturn.objects.create(doc_purchase=doc, reason="defective", created_by=user)
    docs.DocPurchaseReturnItem.objects.create(
        doc_purchase_return=record, product=line.product, quantity=Decimal("1"), purchase_price=line.purchase_price,
        created_by=user,
    )
    record.status = "completed"
    record.save()
    stamp = at_day(day, 16)
    docs.DocPurchaseReturn.objects.filter(pk=record.pk).update(added_at=stamp)
    record.items.update(added_at=stamp)
    doc.organization_payment_history.filter(source=core.CONSTANTS.ORGANIZATION_PAYMENT_SOURCE.return_).update(added_at=stamp)


def apply_later_payments(orders, purchases, customers, today, user):
    for idx, (order, day) in enumerate(orders):
        order.refresh_from_db()
        if idx % 3 or day + timedelta(days=7) > today or order.remaining_balance <= 0:
            continue
        amount = (order.remaining_balance * (Decimal("1") if idx % 2 else Decimal(".63"))).quantize(MONEY)
        payment = core.PaymentHistory(doc_order=order, customer=order.customer, amount=amount)
        record_customer_payment(payment, user)
        core.PaymentHistory.objects.filter(pk=payment.pk).update(added_at=at_day(day + timedelta(days=7), 10))
    for idx, (purchase_doc, day) in enumerate(purchases):
        purchase_doc.refresh_from_db()
        if idx % 8 or day + timedelta(days=9) > today or purchase_doc.remaining_balance <= 0:
            continue
        amount = (purchase_doc.remaining_balance * Decimal(".52")).quantize(MONEY)
        payment = core.OrganizationPaymentHistory(doc_purchase=purchase_doc, amount=amount)
        record_organization_payment(payment, user)
        core.OrganizationPaymentHistory.objects.filter(pk=payment.pk).update(added_at=at_day(day + timedelta(days=9), 11))
    for idx, customer in enumerate(customers[::8]):
        debt_day = today - timedelta(days=50 - idx)
        manual = create_manual_debt(
            customer=customer, amount=Decimal(180000 + idx * 17000), debt_date=debt_day,
            note="Demo · boshlang‘ich qoldiq", user=user,
        )
        core.CustomerManualDebt.objects.filter(pk=manual.pk).update(added_at=at_day(debt_day, 8))
        if idx % 3 == 0:
            payment = core.PaymentHistory(customer=customer, amount=Decimal("120000"), old_debt=True)
            record_customer_payment(payment, user)
            core.PaymentHistory.objects.filter(pk=payment.pk).update(added_at=at_day(debt_day + timedelta(days=14), 10))


def build_dataset():
    random = Random(120926)
    users = create_users()
    admin = users[core.CONSTANTS.ROLE.admin]
    operator = users[core.CONSTANTS.ROLE.seller]
    products, costs = create_catalog(admin)
    customers = [
        core.Customer.objects.create(
            first_name=f"«{CLIENT_PREFIXES[idx % 10]}»",
            last_name=f"{CLIENT_KINDS[(idx // 10) % 5]} {idx + 1:03}",
            phone_number=f"+998 00 000 {idx // 100:02} {idx % 100:02}",
            address=f"Demo hududi · {idx % 12 + 1}-sektor",
            created_by=operator,
        )
        for idx in range(200)
    ]
    today = timezone.localdate()
    start = today - timedelta(days=223)
    orders, purchases = [], []
    for idx in range(20):
        doc, _ = purchase(products[idx * 6:(idx + 1) * 6], costs, idx, start - timedelta(days=1), admin, random)
        purchases.append((doc, start - timedelta(days=1)))
    warehouse = list(docs.Warehouse.objects.select_related("product__category").filter(quantity__gt=5).order_by("pk"))
    for row in docs.Warehouse.objects.order_by("pk"):
        row.sell_price = (costs[row.product_id] * Decimal("1.33")).quantize(MONEY)
        row.save(update_fields=["sell_price"])
    for row in warehouse:
        row.sell_price = (costs[row.product_id] * Decimal("1.33")).quantize(MONEY)
    stock_products = [row.product for row in warehouse]

    purchase_index, sale_index = 20, 0
    for offset in range(224):
        day = start + timedelta(days=offset)
        next_purchase = 20 + (offset + 1) * 160 // 224
        while purchase_index < next_purchase:
            doc, lines = purchase(random.sample(stock_products, 7), costs, purchase_index, day, admin, random)
            if purchase_index % 11 == 0:
                purchase_return(doc, lines[0], day, admin)
            purchases.append((doc, day))
            purchase_index += 1
        daily_sales = 2 + (offset % 5)
        for _ in range(daily_sales):
            order, lines = sale(warehouse, customers, operator, sale_index, day, random)
            if order.is_completed:
                if sale_index % 19 == 0:
                    sale_return(order, lines[0], day, operator)
                orders.append((order, day))
            sale_index += 1
    apply_later_payments(orders, purchases, customers, today, operator)
    return [order.pk for order, _ in orders[-8:]]


def warm_waybills(order_ids):
    count = 0
    for order in docs.DocOrder.objects.filter(pk__in=order_ids).select_related("customer"):
        for lang in ("ru", "uz"):
            with translation.override(lang):
                ensure_waybill_pdf(order)
            count += 1
    return count
