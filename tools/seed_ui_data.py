"""Seed data for the headless UI check (dev only, never run on the client).

Run:  DB_NAME=ekopen_ui python manage.py shell < tools/seed_ui_data.py

Creates, only if missing, through the real model/service logic (so save() side effects run):
a superuser "ui_check" with an unusable password, one pending order, one completed order
(DocOrderService.complete_order), one order return, one purchase written to the warehouse,
one purchase return, one customer payment, one manual debt and one Telegram recipient; for the customer bot a
linked customer, a customer who blocked the bot (each with a completed sale), an unlinked customer and two pending
link requests (one with a verified phone that matches the unlinked customer). For the public site: SiteSettings with
realistic Andijan data (placeholder phone +998 90 000 00 00, the home page's numbers and 5 FAQ lines) and 8 works with generated placeholder photos across all
categories, 2 of them hidden; the "UI-check ega" recipient may post to the site. For the calculator: the CRM
products "Rom profili", "Deraza profili", "Eshik profili" with warehouse prices, every default material active
(profiles from those products, the rest with manual prices) and calc_enabled on. For the site leads: the
"UI-check usta" recipient (fake chat id, receives_site_leads) and 12 leads across the three sources and four statuses,
two of them with a failed / blocked bot delivery (made directly, never through the anti-spam service).
Prints "key=id" lines that tools/ui_check.py reads.
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as doc_models
from src.services.doc_order_service import DocOrderService
from src.services.manual_debt import create_manual_debt
from src.services.site_images import add_photo

TAG = "UI-check"
User = get_user_model()

user = User.objects.filter(username="ui_check").first()
if user is None:
    user = User.objects.create_superuser(username="ui_check", email="", password=None)
    user.set_unusable_password()
    user.save()

category, _ = core_models.ProductCategory.objects.get_or_create(name=f"{TAG} kategoriya")
measurement, _ = core_models.ProductMeasurement.objects.get_or_create(name=f"{TAG} dona")
product1, _ = core_models.Product.objects.get_or_create(
    name=f"{TAG} mahsulot 1", defaults={"category": category, "measurement": measurement})
product2, _ = core_models.Product.objects.get_or_create(
    name=f"{TAG} mahsulot 2", defaults={"category": category, "measurement": measurement})
customer, _ = core_models.Customer.objects.get_or_create(
    first_name=TAG, last_name="haridor", defaults={"created_by": user, "phone_number": "+998000000000"})

warehouse1 = doc_models.Warehouse.objects.filter(product=product1).order_by("id").first()
if warehouse1 is None:
    warehouse1 = doc_models.Warehouse.objects.create(product=product1, quantity=100, sell_price=Decimal("10000.00"))
warehouse2 = doc_models.Warehouse.objects.filter(product=product2).order_by("id").first()
if warehouse2 is None:
    warehouse2 = doc_models.Warehouse.objects.create(product=product2, quantity=100, sell_price=Decimal("5000.00"))


def make_order(quantity, paid_amount=Decimal("0")):
    order = doc_models.DocOrder.objects.create(
        customer=customer, paid_amount=paid_amount, payment_method="cash", created_by=user)
    doc_models.DocOrderItem.objects.create(doc_order=order, product=warehouse1, quantity=quantity)
    order.calculate_total_sum()
    return order


pending_order = doc_models.DocOrder.objects.filter(customer=customer, status="pending").order_by("id").first()
if pending_order is None:
    pending_order = make_order(2)

completed_order = doc_models.DocOrder.objects.filter(customer=customer, is_completed=True).order_by("id").first()
if completed_order is None:
    completed_order = make_order(3, paid_amount=Decimal("10000.00"))
    completed_order.status = "completed"
    completed_order.save()
    DocOrderService.complete_order(completed_order)
    completed_order.refresh_from_db()

order_return = doc_models.DocOrderReturn.objects.filter(doc_order=completed_order).order_by("id").first()
if order_return is None:
    order_return = doc_models.DocOrderReturn.objects.create(
        doc_order=completed_order, reason=f"{TAG} nuqson", created_by=user)
    doc_models.DocOrderReturnItem.objects.create(return_order=order_return, product=warehouse1, quantity=1)

purchase = doc_models.DocPurchase.objects.filter(supplier=f"{TAG} zavod").order_by("id").first()
if purchase is None:
    with transaction.atomic():
        purchase = doc_models.DocPurchase.objects.create(supplier=f"{TAG} zavod", created_by=user)
        doc_models.DocPurchaseItem.objects.create(
            doc_purchase=purchase, product=product1, quantity=10, purchase_price=Decimal("7000.00"))
        purchase.paid_amount = Decimal("20000.00")
        purchase.status = "completed"
        purchase.save()  # calculation(): residual + organization debt/payment rows

purchase_return = doc_models.DocPurchaseReturn.objects.filter(doc_purchase=purchase).order_by("id").first()
if purchase_return is None:
    purchase_return = doc_models.DocPurchaseReturn.objects.create(
        doc_purchase=purchase, reason="defective", created_by=user)
    doc_models.DocPurchaseReturnItem.objects.create(
        doc_purchase_return=purchase_return, product=product1, quantity=1, purchase_price=Decimal("7000.00"))

customer_payment = core_models.PaymentHistory.objects.filter(
    customer=customer, source=core_models.CONSTANTS.PAYMENT_SOURCE.manual).order_by("id").first()
if customer_payment is None:
    customer_payment = core_models.PaymentHistory.objects.create(
        customer=customer, doc_order=completed_order, amount=Decimal("0"),
        payment_type="payment", created_by=user)

organization_payment = core_models.OrganizationPaymentHistory.objects.filter(
    doc_purchase=purchase, source=core_models.CONSTANTS.ORGANIZATION_PAYMENT_SOURCE.manual).order_by("id").first()
if organization_payment is None:
    organization_payment = core_models.OrganizationPaymentHistory.objects.create(
        doc_purchase=purchase, amount=Decimal("0"), payment_type="payment", created_by=user)

manual_debt = core_models.CustomerManualDebt.objects.filter(customer=customer).order_by("id").first()
if manual_debt is None:
    manual_debt = create_manual_debt(
        customer=customer, amount=Decimal("15000.00"), debt_date=timezone.localdate(),
        note=f"{TAG} zaryadlovchi", user=user)

recipient = core_models.TelegramRecipient.objects.filter(name=f"{TAG} ega").first()
if recipient is None:
    recipient = core_models.TelegramRecipient.objects.create(name=f"{TAG} ega", chat_id=999000111, is_active=False)

# customer bot (docs/OZGARISHLAR.md "Haridorlar uchun Telegram bot"): a linked customer with a sale, a payment and a
# manual debt, a customer who blocked the bot, an unlinked one whose verified phone matches a pending request
tg_linked, _ = core_models.Customer.objects.get_or_create(
    first_name=f"{TAG} ulangan", last_name="haridor", defaults={"created_by": user, "phone_number": "+998 91 111 22 33"})
tg_blocked, _ = core_models.Customer.objects.get_or_create(
    first_name=f"{TAG} bloklagan", last_name="haridor", defaults={"created_by": user, "phone_number": "+998 91 444 55 66"})
tg_unlinked, _ = core_models.Customer.objects.get_or_create(
    first_name=f"{TAG} yangi", last_name="haridor", defaults={"created_by": user, "phone_number": "90 777 88 99"})
for tg_customer, chat_id, blocked in ((tg_linked, 999000201, False), (tg_blocked, 999000202, True)):
    core_models.CustomerTelegram.objects.get_or_create(
        customer=tg_customer, defaults={"chat_id": chat_id, "tg_name": f"{tg_customer.first_name} TG",
                                        "tg_username": f"ui_check_{chat_id}", "linked_by": user, "is_blocked": blocked})


def tg_order(tg_customer):
    order = doc_models.DocOrder.objects.filter(customer=tg_customer, is_completed=True).order_by("id").first()
    if order is None:
        order = doc_models.DocOrder.objects.create(
            customer=tg_customer, paid_amount=Decimal("5000.00"), payment_method="cash", created_by=user)
        doc_models.DocOrderItem.objects.create(doc_order=order, product=warehouse2, quantity=2)
        order.calculate_total_sum()
        order.status = "completed"
        order.save()
        DocOrderService.complete_order(order)  # queues the automatic waybill for a linked customer
    return order


tg_linked_order = tg_order(tg_linked)
tg_blocked_order = tg_order(tg_blocked)
if not core_models.CustomerManualDebt.objects.filter(customer=tg_linked).exists():
    create_manual_debt(customer=tg_linked, amount=Decimal("7000.00"), debt_date=timezone.localdate(),
                       note=f"{TAG} qo'shimcha qarz", user=user)
core_models.CustomerTelegram.objects.filter(customer=tg_unlinked).delete()  # --flows links it; start unlinked
tg_request, _ = core_models.TelegramLinkRequest.objects.get_or_create(
    chat_id=999000203, defaults={"tg_name": "Yangi Haridor", "tg_username": "ui_check_new",
                                 "phone": "998907778899", "phone_verified": True})
core_models.TelegramLinkRequest.objects.filter(pk=tg_request.pk).update(status="pending")
core_models.TelegramLinkRequest.objects.get_or_create(
    chat_id=999000204, defaults={"tg_name": "Telefonsiz hisob", "tg_username": ""})



def placeholder_photo(seed, kind):
    """A drawn 1600x1200 JPEG: sky, a wall and a white PVC window or door (no real photo is committed)."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1600, 1200), (200, 225, 240))
    draw = ImageDraw.Draw(img)
    wall = [(214, 196, 170), (188, 160, 140), (226, 220, 206), (170, 182, 190)][seed % 4]
    draw.rectangle([0, 260, 1600, 1200], fill=wall)
    for row in range(260, 1200, 60):
        draw.line([0, row, 1600, row], fill=tuple(c - 18 for c in wall), width=3)
    if kind == "door":
        frame = [560, 330, 1040, 1200]
    elif kind == "balcony":
        frame = [200, 360, 1400, 980]
    else:
        frame = [400, 380, 1200, 980]
    draw.rectangle(frame, fill=(246, 247, 248), outline=(120, 120, 120), width=6)
    inner = [frame[0] + 40, frame[1] + 40, frame[2] - 40, frame[3] - (40 if kind != "door" else 520)]
    draw.rectangle(inner, fill=(150, 190, 215), outline=(230, 232, 235), width=10)
    if kind != "door":
        middle = (inner[0] + inner[2]) // 2
        draw.line([middle, inner[1], middle, inner[3]], fill=(246, 247, 248), width=24)
    draw.polygon([(inner[0] + 30, inner[3] - 30), (inner[0] + 200, inner[1] + 30), (inner[0] + 260, inner[1] + 30),
                  (inner[0] + 90, inner[3] - 30)], fill=(185, 215, 232))
    buffer = BytesIO()
    img.save(buffer, "JPEG", quality=85)
    buffer.seek(0)
    return buffer


site = core_models.SiteSettings.get_solo()
if not site.phone_1:
    site.company_name = "Ekopenchi"
    site.tagline = "Plastik deraza, eshik va balkonlar — Andijonda"
    site.phone_1, site.phone_2 = "+998900000000", "+998910000000"
    site.telegram_username = "ekopenchi_usta"
    site.instagram_url = "https://instagram.com/ekopenchi"
    site.address = "Andijon shahri"
    site.map_url = "https://yandex.uz/maps/?text=Andijon"
    site.working_hours = "Har kuni 8:00–20:00"
    site.about = ("Andijonda 10 yildan beri plastik deraza, eshik va balkon yasaymiz va o'rnatamiz.\n"
                  "O'lchovga bepul boramiz, ishga kafolat beramiz.")
    site.services_text = ("Plastik deraza yasash va o'rnatish\nKirish va xona eshiklari\nBalkon va lodjiyani yopish\n"
                          "Bepul o'lchov olish\nEski derazani almashtirish\nTo'r va podokonnik o'rnatish")
    site.save()

# the home page's content fields (docs/OZGARISHLAR.md "Sayt dizayni"): filled once, the owner edits them later
if site.years_experience is None:
    site.years_experience, site.projects_count, site.warranty_years = 12, 800, 5
    site.faq_text = ("O'lchov pullikmi? | Yo'q, Andijon shahri bo'ylab bepul.\n"
                     "Necha kunda tayyor bo'ladi? | Odatda 3–7 ish kuni.\n"
                     "Qanday profil ishlatasiz? | Ekopen ko'p kamerali profili, ichida po'lat armatura.\n"
                     "Eski romni olib tashlaysizmi? | Ha, eski romni olib, joyini tozalab o'rnatamiz.\n"
                     "Kafolat beriladimi? | Ha, profil va o'rnatish ishiga 5 yil kafolat.")
    site.save(update_fields=["years_experience", "projects_count", "warranty_years", "faq_text", "updated_at"])

SITE_WORKS = [
    ("Uch tavaqali oq deraza, Bobur shoh ko'chasi", "window", True, 2),
    ("Kirish eshigi, oq profil", "door", True, 1),
    ("Balkonni to'liq yopish, 5 metr", "balcony", True, 3),
    ("Oshxona derazasi va podokonnik", "window", True, 1),
    ("Ikki tavaqali xona eshigi", "door", True, 2),
    ("Do'kon vitrinasi", "other", True, 1),
    ("Yashirin ish: lodjiya", "balcony", False, 1),
    ("Yashirin ish: deraza", "window", False, 1),
]
site_works = []
for index, (title, kind, published, photos) in enumerate(SITE_WORKS):
    work = core_models.SiteWork.objects.filter(title=title).first()
    if work is None:
        work = core_models.SiteWork.objects.create(
            title=title, category=kind, is_published=published, source=core_models.SiteWork.Source.WEB,
            description="Profil: 70 mm, 5 kamerali. Oyna: ikki qavatli, energiya tejaydigan." if index % 2 == 0 else "",
            published_at=timezone.now() - timedelta(days=index * 3), created_by=user)
        for number in range(photos):
            add_photo(work, placeholder_photo(index + number, kind))
    site_works.append(work)
core_models.TelegramRecipient.objects.filter(name=f"{TAG} ega").update(can_post_to_site=True)

# calculator: the three profiles are CRM products with a warehouse sale price (per 6 m bar), the impost uses the
# frame profile (so frame + impost share bars), every other material has a manual price; switched on here only
profile_category, _ = core_models.ProductCategory.objects.get_or_create(name="Profil")
bar, _ = core_models.ProductMeasurement.objects.get_or_create(name="dona (6 m)")
PROFILE_PRICES = {"Rom profili": "210000", "Deraza profili": "230000", "Eshik profili": "320000"}
profiles = {}
for name, price in PROFILE_PRICES.items():
    profile, _ = core_models.Product.objects.get_or_create(
        name=name, defaults={"category": profile_category, "measurement": bar})
    if not doc_models.Warehouse.objects.filter(product=profile).exists():
        doc_models.Warehouse.objects.create(product=profile, quantity=Decimal("40"), sell_price=Decimal(price))
    profiles[name] = profile
CALC_PRODUCTS = {"Rom profili": "Rom profili", "Impost": "Rom profili", "Deraza tabaqasi profili": "Deraza profili",
                 "Eshik profili": "Eshik profili"}
CALC_MANUAL_PRICES = {"Armatura": "12000", "Oyna (steklopaket)": "180000", "Sendvich panel": "150000",
                      "Rezina": "3000", "Shtapik": "4000", "Deraza furniturasi": "250000",
                      "Fortochka furniturasi": "120000", "Eshik furniturasi (tutqich, qulf, oshiq-moshiq)": "450000",
                      "Porog": "80000"}
for component in core_models.CalcComponent.objects.filter(is_active=False):
    if component.name in CALC_PRODUCTS:
        component.price_source = core_models.CalcComponent.PriceSource.PRODUCT
        component.product = profiles[CALC_PRODUCTS[component.name]]
    elif component.name in CALC_MANUAL_PRICES:
        component.manual_price = Decimal(CALC_MANUAL_PRICES[component.name])
    else:
        continue
    component.is_active = True
    component.save()
if not site.calc_enabled:
    site.calc_enabled = True
    site.save(update_fields=["calc_enabled", "updated_at"])

# site leads (docs/OZGARISHLAR.md "Saytdan arizalar"): fake numbers +998 90 000 0x xx only
lead_usta, _ = core_models.TelegramRecipient.objects.get_or_create(
    chat_id=999000301, defaults={"name": f"{TAG} usta", "receives_site_leads": True})
LEAD_UA = "ui-check-seed"
if not core_models.SiteLead.objects.filter(user_agent=LEAD_UA).exists():
    from src.services.calculator import pricing, schema
    from src.services.site_leads import construction_hash

    door_templates = list(core_models.CalcTemplate.objects.filter(is_active=True).order_by("kind", "position", "id"))
    Lead, Delivery = core_models.SiteLead, core_models.SiteLeadDelivery
    statuses = ["new", "new", "new", "contacted", "contacted", "agreed", "agreed", "rejected", "new", "contacted",
                "new", "agreed"]
    sources = ["calculator", "contact", "work", "calculator", "work", "calculator", "contact", "calculator",
               "calculator", "contact", "work", "calculator"]
    names = ["Dilshod Karimov", "Malika Tursunova", "Jasur Xolmatov", "Nodira Alimova", "Sardor Yusupov",
             "Gulnora Rahimova", "Bekzod Ergashev", "Shahnoza Qodirova", "Otabek Mirzayev", "Zarina Usmonova",
             "Akmal Tojiboyev", "Feruza Nazarova"]
    for index, (status, source, name) in enumerate(zip(statuses, sources, names)):
        construction, price, template_name = None, None, ""
        if source == "calculator":
            template = door_templates[index % len(door_templates)]
            construction = dict(template.structure, qty=1 + index % 3)
            template_name = template.name
            result = pricing.estimate(schema.validate(construction, site), site=site)
            price = result.price if result.ok else None
        lead = Lead.objects.create(
            source=source, work=site_works[index % 3] if source == "work" else None, name=name,
            phone=f"+99890000{index:02d}{index:02d}", comment="Ertalab qo'ng'iroq qiling" if index % 4 == 0 else "",
            construction=construction, construction_hash=construction_hash(construction) if construction else "",
            template_name=template_name, estimate_price=price, status=status, ip_hash=f"{index:064d}",
            user_agent=LEAD_UA, status_changed_by="" if status == "new" else f"{TAG} usta",
            status_changed_at=None if status == "new" else timezone.now() - timedelta(hours=index))
        Lead.objects.filter(pk=lead.pk).update(added_at=timezone.now() - timedelta(hours=index * 7))
        delivery = Delivery(lead=lead, recipient=lead_usta, status=Delivery.STATUS_SENT, message_id=1000 + index,
                            sent_at=timezone.now() - timedelta(hours=index * 7))
        if index == 4:
            delivery.status, delivery.attempts, delivery.last_error = Delivery.STATUS_FAILED, 5, "Telegram so'rovni rad etdi"
            delivery.sent_at = delivery.message_id = None
        elif index == 7:
            delivery.status, delivery.attempts = Delivery.STATUS_BLOCKED, 1
            delivery.last_error, delivery.sent_at, delivery.message_id = "Qabul qiluvchi botni bloklagan", None, None
        delivery.save()
site_lead = core_models.SiteLead.objects.filter(user_agent=LEAD_UA, source="calculator").order_by("id").first()

ids = {
    "user": user.id,
    "customer": customer.id,
    "category": category.id,
    "measurement": measurement.id,
    "product": product1.id,
    "warehouse": warehouse1.id,
    "pending_order": pending_order.id,
    "completed_order": completed_order.id,
    "order_return": order_return.id,
    "purchase": purchase.id,
    "purchase_return": purchase_return.id,
    "customer_payment": customer_payment.id,
    "organization_payment": organization_payment.id,
    "manual_debt": manual_debt.id,
    "telegram_recipient": recipient.id,
    "tg_customer_linked": tg_linked.id,
    "tg_customer_blocked": tg_blocked.id,
    "tg_customer_unlinked": tg_unlinked.id,
    "tg_linked_order": tg_linked_order.id,
    "tg_blocked_order": tg_blocked_order.id,
    "tg_request": tg_request.id,
    "site_work": site_works[0].id,
    "site_work_hidden": site_works[-1].id,
    "calc_component": core_models.CalcComponent.objects.get(name="Rom profili").id,
    "calc_template": core_models.CalcTemplate.objects.get(kind="door", name="Eshik 1 tabaqali").id,
    "site_lead": site_lead.id,
    "lead_recipient": lead_usta.id,
}
for key, value in ids.items():
    print(f"{key}={value}")
