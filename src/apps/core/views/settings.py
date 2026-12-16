from django.contrib import messages
from django.db import transaction
from datetime import timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

import src.core.models as models
import src.apps.core.forms as forms
from src.apps.core.forms.base import FORM_ERROR_SUMMARY
from src.services.telegram import (
    get_telegram_bot_token, check_telegram_token, is_telegram_reachable, send_text, STATUS_OFFLINE,
)

from src.services.telegram_bot.daily_report import catchup_days, mark_today_pending, report_time

SETTINGS_URL = "/settings/telegram"
TEST_MESSAGE_TEXT = "Ekopen CRM: sinov xabari"
BOT_ALIVE_WINDOW = timedelta(minutes=2)
REPORT_DAYS_SHOWN = 7


def _recipient_or_404(request):
    return get_object_or_404(models.TelegramRecipient, pk=request.POST.get("recipient_id"))


def telegram_settings_view(request):
    if not request.user.is_superuser:
        messages.error(request, "Bu sahifa faqat administrator uchun.")
        return redirect("home")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "check":
            token = get_telegram_bot_token()
            if not token:
                messages.error(request, "Token kiritilmagan.")
            else:
                ok, text = check_telegram_token(token)
                if ok:
                    messages.success(request, f"Bot ishlayapti: {text}")
                else:
                    messages.error(request, text)
            return redirect(SETTINGS_URL)

        if action == "add_recipient":
            form = forms.TelegramRecipientForm(request.POST)
            if form.is_valid():
                recipient = form.save(commit=False)
                recipient.created_by = request.user
                recipient.save()
                messages.success(request, "Qabul qiluvchi qo'shildi")
                return redirect(SETTINGS_URL)
            # the same page again with the typed values and the messages under the fields
            messages.error(request, FORM_ERROR_SUMMARY)
            return render_settings(request, recipient_form=form)

        if action == "toggle_recipient":
            recipient = _recipient_or_404(request)
            if not recipient.is_active and models.CustomerTelegram.objects.filter(chat_id=recipient.chat_id).exists():
                # one chat is never staff and customer at once: the staff menu would hide the customer menu
                messages.error(request, f"Yoqib bo'lmaydi: bu Telegram hisob haridorga ulangan ({recipient.name}).")
                return redirect(SETTINGS_URL)
            recipient.is_active = not recipient.is_active
            recipient.modified_by = request.user
            recipient.save(update_fields=["is_active", "modified_by", "updated_at"])
            state = "yoqildi" if recipient.is_active else "o'chirildi"
            messages.success(request, f"Qabul qiluvchi {state}: {recipient.name}")
            return redirect(SETTINGS_URL)

        if action == "toggle_site_recipient":
            recipient = _recipient_or_404(request)
            recipient.can_post_to_site = not recipient.can_post_to_site
            recipient.modified_by = request.user
            recipient.save(update_fields=["can_post_to_site", "modified_by", "updated_at"])
            state = "endi saytga rasm joylay oladi" if recipient.can_post_to_site else "endi saytga rasm joylay olmaydi"
            messages.success(request, f"{recipient.name} {state}")
            return redirect(SETTINGS_URL)

        if action == "toggle_leads_recipient":
            recipient = _recipient_or_404(request)
            recipient.receives_site_leads = not recipient.receives_site_leads
            recipient.modified_by = request.user
            recipient.save(update_fields=["receives_site_leads", "modified_by", "updated_at"])
            state = "endi saytdan arizalarni oladi" if recipient.receives_site_leads else "endi saytdan arizalarni olmaydi"
            messages.success(request, f"{recipient.name} {state}")
            return redirect(SETTINGS_URL)

        if action == "delete_recipient":
            recipient = _recipient_or_404(request)
            recipient.delete()
            messages.success(request, "Qabul qiluvchi o'chirildi")
            return redirect(SETTINGS_URL)

        if action == "send_report_now":
            # only marks today's reports as pending: the bot process sends them, never this web request
            count = mark_today_pending(timezone.now())
            if not count:
                messages.error(request, "Faol qabul qiluvchi yo'q.")
            elif bot_is_running(models.TelegramBotState.objects.filter(singleton_key=1).first()):
                messages.success(request, "Bugungi hisobot navbatga qo'yildi: bot uni 1 daqiqa ichida yuboradi.")
            else:
                messages.warning(request, "Bugungi hisobot navbatga qo'yildi, lekin bot hozir ishlamayapti: "
                                          "bot yoqilganda yuboriladi.")
            return redirect(SETTINGS_URL)

        if action == "save_switches":
            settings_row = models.TelegramSettings.load()
            switches = forms.CustomerNotifySwitchesForm(request.POST, instance=settings_row)
            if switches.is_valid():
                row = switches.save(commit=False)
                row.modified_by = request.user
                row.save()
                messages.success(request, "Haridorlarga xabarlar sozlamasi saqlandi")
            return redirect(SETTINGS_URL + "#customer-notify")

        if action == "test_recipient":
            recipient = _recipient_or_404(request)
            if not is_telegram_reachable():
                messages.error(request, f"{STATUS_OFFLINE}.")
            else:
                ok, text = send_text(recipient.chat_id, TEST_MESSAGE_TEXT)
                if ok:
                    messages.success(request, f"Sinov xabari yuborildi: {recipient.name}")
                else:
                    messages.error(request, text)
            return redirect(SETTINGS_URL)

        form = forms.TelegramSettingsForm(request.POST)
        if form.is_valid():
            token = form.cleaned_data["bot_token"]
            if token is None:
                messages.info(request, "Token o'zgarmadi")
            else:
                with transaction.atomic():
                    settings_row = models.TelegramSettings.objects.select_for_update().filter(singleton_key=1).first()
                    if settings_row is None:
                        settings_row = models.TelegramSettings(singleton_key=1, created_by=request.user)
                    settings_row.bot_token = token
                    settings_row.modified_by = request.user
                    settings_row.save()
                messages.success(request, "Token saqlandi")
            return redirect(SETTINGS_URL)
        messages.error(request, FORM_ERROR_SUMMARY)
        return render_settings(request, form=form)

    return render_settings(request)


def bot_is_running(state) -> bool:
    return bool(state and state.last_seen_at and timezone.now() - state.last_seen_at <= BOT_ALIVE_WINDOW)


def daily_report_table(recipients):
    """The last 7 days (newest first) x recipients: one DailyReportDelivery or None per cell."""
    today = timezone.localdate()
    days = [today - timedelta(days=offset) for offset in range(REPORT_DAYS_SHOWN)]
    deliveries = {
        (row.report_date, row.recipient_id): row
        for row in models.DailyReportDelivery.objects.filter(report_date__in=days)
    }
    return [{"day": day, "cells": [deliveries.get((day, r.pk)) for r in recipients]} for day in days]


def render_settings(request, form=None, recipient_form=None):
    settings_row = models.TelegramSettings.objects.select_related("modified_by").filter(singleton_key=1).first()
    bot_state = models.TelegramBotState.objects.filter(singleton_key=1).first()
    recipients = list(models.TelegramRecipient.objects.all())
    context = {
        "form": form or forms.TelegramSettingsForm(),
        "recipient_form": recipient_form or forms.TelegramRecipientForm(),
        "recipients": recipients,
        "bot_state": bot_state,
        "bot_running": bot_is_running(bot_state),
        "report_rows": daily_report_table(recipients),
        "report_time": report_time().strftime("%H:%M"),
        "catchup_days": catchup_days(),
        "is_online": is_telegram_reachable(),
        "masked_token": settings_row.masked_token if settings_row else "",
        "switches_form": forms.CustomerNotifySwitchesForm(instance=settings_row or models.TelegramSettings()),
        "linked_customers": models.CustomerTelegram.objects.count(),
        "updated_at": settings_row.updated_at if settings_row and settings_row.bot_token else None,
        "modified_by": settings_row.modified_by if settings_row else None,
    }
    return render(request, "pages/settings/telegram.html", context)
