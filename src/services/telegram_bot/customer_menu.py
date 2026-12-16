"""Screens of the customer bot: (text, reply_markup) for a linked customer. Every query is filtered by the linked
customer's id; nothing here takes an id from the chat. Plain text (no parse mode), Uzbek Latin, money with spaces
between thousands and "so'm", dates dd.mm.YYYY, every text cut to Telegram's 4096 characters."""
from decimal import Decimal

from django.utils import timezone

from src.services import customer_debt
from src.services.daily_summary import format_sum
from src.services.telegram_bot import keyboards

MESSAGE_MAX = 4096
NOTE_MAX = 300  # 10 manual debts with a 500-character note each would not fit into one message

NO_DEBT = "✅ Qarzingiz yo'q. Rahmat!"
NO_ORDERS = "🧾 Hali xarid yo'q."
NO_OPEN_ORDERS = "🧾 Qarzli xarid yo'q. Rahmat!"
NO_PAYMENTS = "💵 Hali to'lov qilinmagan."
NO_MANUAL_DEBTS = "➕ Qo'shimcha qarz yozilmagan."
ORDERS_HINT = "Yuk xatini olish uchun xarid raqamini bosing."
HELP = ("Pastdagi tugmalardan birini bosing:\n"
        "💰 Qarzim — umumiy qarzingiz va u nimadan iboratligi\n"
        "🧾 Xaridlarim — xaridlaringiz va yuk xatlari\n"
        "💵 To'lovlarim — qilgan to'lovlaringiz")


def money(value) -> str:
    return f"{format_sum(value)} so'm"


def day(value) -> str:
    if not value:
        return "—"
    if hasattr(value, "hour"):
        value = timezone.localtime(value)
    return value.strftime("%d.%m.%Y")


def fit(text, limit=MESSAGE_MAX) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def short(text, limit) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def greeting(customer) -> str:
    name = (customer.first_name or "").strip()
    hello = f"Assalomu alaykum, {short(name, 40)}!" if name else "Assalomu alaykum!"
    return f"{hello}\nBu yerda qarzingiz, xaridlaringiz va to'lovlaringiz ko'rinadi.\n\n{HELP}"


# ---------- 💰 Qarzim ----------

def debt_text(b) -> str:
    if b.total <= 0:
        lines = [NO_DEBT]
        if b.overpaid:
            lines.append(f"💚 Ortiqcha to'lovingiz: {money(b.overpaid)}")
    else:
        lines = [f"💰 Umumiy qarzingiz: {money(b.total)}", "", "Shundan:",
                 f"🧾 Xaridlardan: {money(b.from_purchases)} ({b.open_orders_count} ta xarid)"]
        if b.additional or b.manual_added or b.old_debt_paid:
            # qo'shilgan + avvalgi − to'langan = additional, so the two lines above add up to the total
            lines.append(f"➕ Qo'shimcha qarz: {money(b.additional)}")
            lines.append(f"   • qo'shilgan: {money(b.manual_added)}")
            if b.legacy:
                lines.append(f"   • avvalgi qarz: {money(b.legacy)}")
            lines.append(f"   • to'langan: {money(b.old_debt_paid)}")
    if b.last_payment_amount is not None:
        lines += ["", f"Oxirgi to'lov: {day(b.last_payment_at)} · {money(b.last_payment_amount)}"]
    return fit("\n".join(lines))


def debt_view(customer):
    b = customer_debt.debt_breakdown(customer)
    return debt_text(b), keyboards.customer_debt(b.open_orders_count > 0, b.manual_added > 0)


# ---------- 🧾 Xaridlarim / Qarzli xaridlar ----------

def order_line(number, order) -> str:
    total = Decimal(order.total_sum or 0)
    left = total - Decimal(order.paid_amount or 0)
    state = f"qarz {format_sum(left)}" if left > 0 else "to'langan"
    return f"{number}. {order.waybill_number or order.pk} · {day(order.added_at)} · {money(total)} · {state}"


def orders_view(customer, page=1, owing_only=False):
    result = customer_debt.customer_orders(customer, page, owing_only=owing_only)
    kind = "q" if owing_only else "o"
    if not result.rows:
        return (NO_OPEN_ORDERS if owing_only else NO_ORDERS), (
            keyboards.customer_pages(kind, 1, 1, back_to_debt=True) if owing_only else None)
    title = "🧾 Qarzli xaridlaringiz" if owing_only else "🧾 Xaridlaringiz"
    lines = [f"{title} — {result.page}/{result.pages} sahifa", ""]
    lines += [order_line(index, order) for index, order in enumerate(result.rows, start=1)]
    lines += ["", ORDERS_HINT]
    markup = keyboards.customer_orders([o.pk for o in result.rows], kind, result.page, result.pages,
                                       back_to_debt=owing_only)
    return fit("\n".join(lines)), markup


# ---------- 💵 To'lovlarim ----------

def payment_line(payment) -> str:
    if payment.old_debt:
        target = " · qo'shimcha qarz uchun"
    elif payment.doc_order_id and payment.doc_order is not None:
        target = f" · {payment.doc_order.waybill_number or payment.doc_order_id} uchun"
    else:
        target = ""
    return f"{day(payment.added_at)} · {money(payment.amount)}{target}"


def payments_view(customer, page=1):
    result, total_paid = customer_debt.customer_debt_payments(customer, page)
    if not result.rows:
        return NO_PAYMENTS, None
    lines = [f"💵 To'lovlaringiz — {result.page}/{result.pages} sahifa", ""]
    lines += [payment_line(p) for p in result.rows]
    lines += ["", f"Jami to'langan: {money(total_paid)}"]
    return fit("\n".join(lines)), keyboards.customer_pages("p", result.page, result.pages)


# ---------- ➕ Qo'shimcha qarzlar ----------

def manual_debts_view(customer, page=1):
    result = customer_debt.customer_manual_debts(customer, page)
    if not result.rows:
        return NO_MANUAL_DEBTS, keyboards.customer_pages("m", 1, 1, back_to_debt=True)
    lines = [f"➕ Qo'shimcha qarzlaringiz — {result.page}/{result.pages} sahifa", ""]
    lines += [f"{day(row.debt_date)} · {money(row.amount)} — {short(row.note, NOTE_MAX)}" for row in result.rows]
    return fit("\n".join(lines)), keyboards.customer_pages("m", result.page, result.pages, back_to_debt=True)
