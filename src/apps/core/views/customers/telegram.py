from django.contrib import messages
from django.db.models import Case, Count, IntegerField, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.http import require_POST

import src.core.models as models
from src.services.telegram import KIND_BLOCKED, KIND_CHAT_NOT_FOUND, KIND_MESSAGES, is_telegram_reachable
from src.services.telegram_bot import linking
from src.services.telegram_bot.api import TelegramAPI

REQUESTS_URL = "/customers/telegram-requests/"
REQUESTS_TEMPLATE = "pages/customers/telegram_requests.html"
REQUESTS_SHOWN = 50
NOTIFICATIONS_SHOWN = 10
TEST_TEXT = "Ekopen CRM: sinov xabari. Siz do'kon botiga ulangansiz."
LINKED_MESSAGE = "Haridor botga ulandi: {name}. Unga \"Siz … sifatida ulandingiz\" xabari yuboriladi."
STATUS_TABS = (("pending", gettext_lazy("Yangi")), ("rejected", gettext_lazy("Rad etilgan")))


def _customer_or_none(value):
    return models.Customer.objects.filter(pk=value).first() if str(value or "").isdigit() else None


def _request_or_none(value):
    return models.TelegramLinkRequest.objects.filter(pk=value).first() if str(value or "").isdigit() else None


def _link(request, link_request, customer, replace):
    """Runs linking.link_customer; returns None on success, else the LinkError (already shown as a toast unless it
    asks to confirm a replacement)."""
    try:
        linking.link_customer(link_request, customer, request.user, replace=replace)
    except linking.LinkError as error:
        if error.code != "replace":
            messages.error(request, error.message)
        return error
    messages.success(request, gettext(LINKED_MESSAGE).format(name=customer.get_full_name or f"#{customer.pk}"))
    return None


def telegram_requests_view(request):
    """"Telegram so'rovlar": chats that pressed /start in the bot, waiting to be linked to a customer."""
    status = request.GET.get("status") if request.GET.get("status") in dict(STATUS_TABS) else "pending"
    replace_prompt = None
    if request.method == "POST":
        if not linking.can_manage_customer_telegram(request.user):
            messages.error(request, gettext(linking.ERROR_NO_PERMISSION))
            return redirect(REQUESTS_URL)
        action = request.POST.get("action")
        link_request = _request_or_none(request.POST.get("request_id"))
        if link_request is None:
            messages.error(request, gettext(linking.ERROR_NO_REQUEST))
            return redirect(REQUESTS_URL)
        if action == "reject":
            try:
                linking.reject_request(link_request.pk, request.user)
                messages.success(request, gettext("So'rov rad etildi."))
            except linking.LinkError as error:
                messages.error(request, error.message)
            return redirect(REQUESTS_URL)
        customer = _customer_or_none(request.POST.get("customer"))
        if customer is None:
            messages.error(request, gettext("Haridorni ro'yxatdan tanlang."))
            return redirect(REQUESTS_URL)
        error = _link(request, link_request, customer, request.POST.get("replace") == "1")
        if error is None:
            return redirect(REQUESTS_URL)
        if error.code == "replace":
            replace_prompt = {"request_id": link_request.pk, "customer": customer, "message": error.message}
        else:
            return redirect(REQUESTS_URL)

    rows = list(models.TelegramLinkRequest.objects.filter(status=status).order_by("-updated_at", "-id")[:REQUESTS_SHOWN])
    suggestions = linking.suggestions_for(rows) if status == "pending" else {}
    for row in rows:
        row.suggestion = suggestions.get(row.pk)
    counts = dict(models.TelegramLinkRequest.objects.filter(status__in=dict(STATUS_TABS))
                  .values("status").annotate(n=Count("id")).values_list("status", "n"))
    context = {
        "rows": rows,
        "status": status,
        "tabs": [(key, label, counts.get(key, 0)) for key, label in STATUS_TABS],
        "can_manage": linking.can_manage_customer_telegram(request.user),
        "replace_prompt": replace_prompt,
        "bot_username": linking.bot_username() if not rows and status == "pending" else "",
    }
    return render(request, REQUESTS_TEMPLATE, context)


def customer_telegram_context(customer, user):
    """The "Telegram" block of the customer page: the link, or the pending requests (a phone match first), and the
    last 10 messages sent to this customer."""
    link = models.CustomerTelegram.objects.select_related("linked_by").filter(customer=customer).first()
    # one row more than shown: tells whether the "Ko'proq ko'rish" link to the full list is needed
    notifications = list(models.CustomerNotification.objects.filter(customer=customer)
                         .select_related("doc_order").only(
                             "id", "kind", "status", "created_at", "sent_at", "last_error",
                             "doc_order__id", "doc_order__waybill_number")[:NOTIFICATIONS_SHOWN + 1])
    context = {
        "tg_link": link,
        "tg_can_manage": linking.can_manage_customer_telegram(user),
        "tg_notifications": notifications[:NOTIFICATIONS_SHOWN],
        "tg_notifications_more": len(notifications) > NOTIFICATIONS_SHOWN,
        "tg_requests": [],
    }
    if link is None:
        tail = linking.phone_tail(customer.phone_number)
        requests = models.TelegramLinkRequest.objects.filter(status=models.TelegramLinkRequest.STATUS_PENDING)
        if tail:
            requests = requests.annotate(match=Case(
                When(phone_verified=True, phone__endswith=tail, then=Value(0)), default=Value(1),
                output_field=IntegerField())).order_by("match", "-updated_at", "-id")
        else:
            requests = requests.annotate(match=Value(1, output_field=IntegerField())).order_by("-updated_at", "-id")
        context["tg_requests"] = list(requests[:REQUESTS_SHOWN])
    return context


@require_POST
def customer_telegram_action(request, pk):
    """POST /customers/<pk>/telegram: link (request_id[, replace]), unlink, test."""
    customer = get_object_or_404(models.Customer, pk=pk)
    back = f"/customers/{customer.pk}#telegram"
    action = request.POST.get("action")

    if action == "test":
        link = models.CustomerTelegram.objects.filter(customer=customer).first()
        if link is None:
            messages.error(request, gettext("Haridor hali botga ulanmagan."))
        elif not is_telegram_reachable():
            messages.error(request, gettext("Kompyuterda internet yo'q."))
        else:
            send_test_message(request, link)
        return redirect(back)

    if not linking.can_manage_customer_telegram(request.user):
        messages.error(request, gettext(linking.ERROR_NO_PERMISSION))
        return redirect(back)

    if action == "unlink":
        try:
            if linking.unlink_customer(customer, request.user):
                messages.success(request, gettext("Haridor botdan uzildi. Uning so'rovi \"Telegram so'rovlar\"ga qaytdi."))
            else:
                messages.info(request, gettext("Haridor botga ulanmagan edi."))
        except linking.LinkError as error:
            messages.error(request, error.message)
        return redirect(back)

    link_request = _request_or_none(request.POST.get("request_id"))
    if action != "link" or link_request is None:
        messages.error(request, gettext("So'rovni ro'yxatdan tanlang."))
        return redirect(back)
    error = _link(request, link_request, customer, request.POST.get("replace") == "1")
    if error is not None and error.code == "replace":
        messages.warning(request, error.message)
    return redirect(back)


def send_test_message(request, link):
    result = TelegramAPI().send_message(link.chat_id, TEST_TEXT)
    now = timezone.now()
    if result.ok:
        models.CustomerTelegram.objects.filter(pk=link.pk).update(
            last_ok_at=now, is_blocked=False, last_error="", last_error_at=None)
        messages.success(request, gettext("Sinov xabari haridorga yuborildi."))
    elif result.kind in (KIND_BLOCKED, KIND_CHAT_NOT_FOUND):
        models.CustomerTelegram.objects.filter(pk=link.pk).update(
            is_blocked=True, last_error="Haridor botni bloklagan", last_error_at=now)
        messages.error(request, gettext("Haridor botni bloklagan: xabar bormadi."))
    else:
        messages.error(request, KIND_MESSAGES.get(result.kind) or "Telegram xato qaytardi.")
