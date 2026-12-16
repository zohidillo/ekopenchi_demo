"""Reply and inline keyboards of the bot. Callback data is versioned and short (Telegram allows 64 bytes):
v1:cl:<page>                 customer list page
v1:cs:<customer_id>:<page>   customer card (page = where "◀️ Ro'yxatga" returns)
v1:wb:<order_id>             waybill PDF of a completed order
v1:noop                      the "x/y" page counter

Customer menu (linked customers only, src/services/telegram_bot/customer_menu.py), version 2:
v2:o:<page>                  my purchases page          v2:q:<page>   purchases still owing money
v2:p:<page>                  my payments page           v2:m:<page>   additional (manual) debts page
v2:wb:<order_id>             waybill PDF of my own completed order (ownership checked on every press)
v2:d                         the "💰 Qarzim" screen       v2:noop       the "x/y" page counter

Site works (staff with TelegramRecipient.can_post_to_site only; the work id is checked on every press):
sw:cat:<work_id>:<category>  set the category (window | door | balcony | other)
sw:hide:<work_id>            hide from the site          sw:show:<work_id>   show on the site again
sw:del:<work_id>             ask "O'chirilsinmi?"        sw:delok:<work_id>  delete (after "Ha, o'chirish")
sw:no:<work_id>              "Yo'q": back to the work    sw:open:<work_id>   the work from the /ishlar list

Site leads (active recipients with TelegramRecipient.receives_site_leads only; the lead id is checked on every press):
sl:contacted:<lead_id>       "Bog'landim"                sl:agreed:<lead_id>  "Kelishildi"
sl:reject:<lead_id>          "Bekor": asks first         sl:rejected:<lead_id> "Ha, bekor qilish"
sl:no:<lead_id>              "Yo'q": back to the lead
"""
import re

BUTTON_CUSTOMERS = "👥 Haridorlar"
BUTTON_REPORT = "📊 Bugungi hisobot"
BUTTON_SITE_WORKS = "🖼 Saytdagi ishlar"
NUMBERS_PER_ROW = 5

CALLBACK_RE = re.compile(r"^v1:(?:(cl):(\d{1,6})|(cs):(\d{1,12}):(\d{1,6})|(wb):(\d{1,12})|(noop))$")


def cb_list(page):
    return f"v1:cl:{page}"


def cb_customer(customer_id, page):
    return f"v1:cs:{customer_id}:{page}"


def cb_waybill(order_id):
    return f"v1:wb:{order_id}"


CB_NOOP = "v1:noop"


def parse_callback(data):
    """("cl", page) | ("cs", customer_id, page) | ("wb", order_id) | ("noop",) | None when it does not parse."""
    match = CALLBACK_RE.match(data or "")
    if not match:
        return None
    g = match.groups()
    if g[0]:
        return "cl", int(g[1])
    if g[2]:
        return "cs", int(g[3]), int(g[4])
    if g[5]:
        return "wb", int(g[6])
    return ("noop",)


def main_menu(with_site=False):
    """The staff keyboard; "🖼 Saytdagi ishlar" only for a recipient who may post to the site."""
    rows = [[{"text": BUTTON_CUSTOMERS}, {"text": BUTTON_REPORT}]]
    if with_site:
        rows.append([{"text": BUTTON_SITE_WORKS}])
    return {"keyboard": rows, "resize_keyboard": True, "is_persistent": True}


def button(text, data):
    return {"text": text, "callback_data": data}


def customer_list(customer_ids, page, pages, back_page=None):
    """Number buttons 1..n in rows of 5, then ◀️ · x/y · ▶️ (only when pages is given)."""
    back_page = back_page or page
    numbers = [button(str(index), cb_customer(customer_id, back_page))
               for index, customer_id in enumerate(customer_ids, start=1)]
    rows = [numbers[i:i + NUMBERS_PER_ROW] for i in range(0, len(numbers), NUMBERS_PER_ROW)]
    if pages:
        nav = []
        if page > 1:
            nav.append(button("◀️", cb_list(page - 1)))
        nav.append(button(f"{page}/{pages}", CB_NOOP))
        if page < pages:
            nav.append(button("▶️", cb_list(page + 1)))
        rows.append(nav)
    return {"inline_keyboard": rows} if rows else None


def customer_card(orders, back_page):
    rows = [[button(f"📄 {order.waybill_number or order.id}", cb_waybill(order.id))] for order in orders]
    rows.append([button("◀️ Ro'yxatga", cb_list(back_page))])
    return {"inline_keyboard": rows}


# customers see this list too, so it holds only /start; staff still type /haridorlar or press "👥 Haridorlar"
BOT_COMMANDS = [
    {"command": "start", "description": "Menyuni ochish"},
]

# ---------- customer menu (v2) and onboarding ----------

BUTTON_DEBT = "💰 Qarzim"
BUTTON_ORDERS = "🧾 Xaridlarim"
BUTTON_PAYMENTS = "💵 To'lovlarim"
BUTTON_SHARE_PHONE = "📱 Telefon raqamni yuborish"
REMOVE_KEYBOARD = {"remove_keyboard": True}

CUSTOMER_CALLBACK_RE = re.compile(r"^v2:(?:([oqpm]):(\d{1,6})|(wb):(\d{1,12})|(d)|(noop))$")
CB2_NOOP = "v2:noop"
CB2_DEBT = "v2:d"


def cb2_page(kind, page):
    return f"v2:{kind}:{page}"


def cb2_waybill(order_id):
    return f"v2:wb:{order_id}"


def parse_customer_callback(data):
    """("o"|"q"|"p"|"m", page) | ("wb", order_id) | ("d",) | ("noop",) | None when it does not parse."""
    match = CUSTOMER_CALLBACK_RE.match(data or "")
    if not match:
        return None
    g = match.groups()
    if g[0]:
        return g[0], int(g[1])
    if g[2]:
        return "wb", int(g[3])
    if g[4]:
        return ("d",)
    return ("noop",)


def customer_menu():
    return {
        "keyboard": [[{"text": BUTTON_DEBT}], [{"text": BUTTON_ORDERS}, {"text": BUTTON_PAYMENTS}]],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def contact_request():
    """One button that shares the user's own phone number (Telegram asks before sending it)."""
    return {
        "keyboard": [[{"text": BUTTON_SHARE_PHONE, "request_contact": True}]],
        "resize_keyboard": True,
        "one_time_keyboard": True,
    }


def _nav(kind, page, pages):
    nav = []
    if page > 1:
        nav.append(button("◀️", cb2_page(kind, page - 1)))
    nav.append(button(f"{page}/{pages}", CB2_NOOP))
    if page < pages:
        nav.append(button("▶️", cb2_page(kind, page + 1)))
    return nav


def customer_orders(order_ids, kind, page, pages, back_to_debt=False):
    """Number buttons 1..n (each sends that waybill), then ◀️ · x/y · ▶️, then "💰 Qarzim" when opened from there."""
    numbers = [button(str(index), cb2_waybill(order_id)) for index, order_id in enumerate(order_ids, start=1)]
    rows = [numbers[i:i + NUMBERS_PER_ROW] for i in range(0, len(numbers), NUMBERS_PER_ROW)]
    if pages > 1:
        rows.append(_nav(kind, page, pages))
    if back_to_debt:
        rows.append([button(BUTTON_DEBT, CB2_DEBT)])
    return {"inline_keyboard": rows} if rows else None


def customer_pages(kind, page, pages, back_to_debt=False):
    rows = [_nav(kind, page, pages)] if pages > 1 else []
    if back_to_debt:
        rows.append([button(BUTTON_DEBT, CB2_DEBT)])
    return {"inline_keyboard": rows} if rows else None


def customer_debt(open_orders, has_manual):
    rows = []
    if open_orders:
        rows.append([button("🧾 Qarzli xaridlar", cb2_page("q", 1))])
    if has_manual:
        rows.append([button("➕ Qo'shimcha qarzlar", cb2_page("m", 1))])
    rows.append([button(BUTTON_PAYMENTS, cb2_page("p", 1))])
    return {"inline_keyboard": rows}


# ---------- site works (sw:) ----------

SITE_CATEGORIES = (("window", "Deraza"), ("door", "Eshik"), ("balcony", "Balkon"), ("other", "Boshqa"))
SITE_CALLBACK_RE = re.compile(
    r"^sw:(?:(cat):(\d{1,12}):(window|door|balcony|other)|(hide|show|del|delok|no|open):(\d{1,12}))$")


def parse_site_callback(data):
    """("cat", work_id, category) | (action, work_id) | None when it does not parse."""
    match = SITE_CALLBACK_RE.match(data or "")
    if not match:
        return None
    g = match.groups()
    if g[0]:
        return "cat", int(g[1]), g[2]
    return g[3], int(g[4])


def site_work(work_id, category, is_published):
    """Under a work: the category row (✅ on the current one), then hide/show and delete."""
    rows = [[button(("✅ " if code == category else "") + label, f"sw:cat:{work_id}:{code}")
             for code, label in SITE_CATEGORIES]]
    rows.append([
        button("Yashirish", f"sw:hide:{work_id}") if is_published else button("Ko'rsatish", f"sw:show:{work_id}"),
        button("O'chirish", f"sw:del:{work_id}"),
    ])
    return {"inline_keyboard": rows}


def site_delete_confirm(work_id):
    return {"inline_keyboard": [[button("Ha, o'chirish", f"sw:delok:{work_id}"), button("Yo'q", f"sw:no:{work_id}")]]}


def site_list(work_ids):
    numbers = [button(str(index), f"sw:open:{work_id}") for index, work_id in enumerate(work_ids, start=1)]
    return {"inline_keyboard": [numbers]} if numbers else None


# ---------- site leads (sl:) ----------

LEAD_CALLBACK_RE = re.compile(r"^sl:(contacted|agreed|reject|rejected|no):(\d{1,12})$")


def parse_lead_callback(data):
    """(action, lead_id) | None when it does not parse."""
    match = LEAD_CALLBACK_RE.match(data or "") if isinstance(data, str) else None
    return (match.group(1), int(match.group(2))) if match else None


def site_lead(lead_id, status):
    """Under a lead: [Bog'landim] [Bekor] while new, [Kelishildi] [Bekor] when contacted; None (no buttons) after."""
    if status == "new":
        first = button("Bog'landim", f"sl:contacted:{lead_id}")
    elif status == "contacted":
        first = button("Kelishildi", f"sl:agreed:{lead_id}")
    else:
        return None
    return {"inline_keyboard": [[first, button("Bekor", f"sl:reject:{lead_id}")]]}


def site_lead_reject_confirm(lead_id):
    return {"inline_keyboard": [[button("Ha, bekor qilish", f"sl:rejected:{lead_id}"),
                                 button("Yo'q", f"sl:no:{lead_id}")]]}
