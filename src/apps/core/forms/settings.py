from django import forms

import src.core.models as models
from src.services.telegram import TOKEN_RE
from src.apps.core.forms.base import UzbekErrorsMixin


class TelegramSettingsForm(UzbekErrorsMixin, forms.Form):
    bot_token = forms.CharField(
        required=False,
        label="Yangi bot tokeni",
        help_text="Bo'sh qoldirilsa, hozirgi token o'zgarmaydi.",
        widget=forms.PasswordInput(render_value=False, attrs={"class": "input input-bordered w-full", "autocomplete": "off"}),
    )

    def clean_bot_token(self):
        token = (self.cleaned_data.get("bot_token") or "").strip()
        if not token:
            return None  # signal: keep the current token
        if not TOKEN_RE.match(token):
            raise forms.ValidationError("Token formati noto'g'ri. BotFather bergan tokenni to'liq nusxalang.")
        return token


class TelegramRecipientForm(UzbekErrorsMixin, forms.ModelForm):
    class Meta:
        model = models.TelegramRecipient
        fields = ("name", "chat_id", "can_post_to_site", "receives_site_leads")
        widgets = {
            "can_post_to_site": forms.CheckboxInput(attrs={"class": "checkbox checkbox-sm"}),
            "receives_site_leads": forms.CheckboxInput(attrs={"class": "checkbox checkbox-sm"}),
            "name": forms.TextInput(attrs={"class": "input input-bordered w-full", "autocomplete": "off", "maxlength": "100"}),
            "chat_id": forms.NumberInput(attrs={"class": "input input-bordered w-full", "step": "1", "autocomplete": "off"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].error_messages["required"] = "Ism majburiy."
        self.fields["chat_id"].error_messages["required"] = "Telegram ID noto'g'ri."
        self.fields["chat_id"].error_messages["invalid"] = "Telegram ID noto'g'ri."
        self.fields["chat_id"].error_messages["unique"] = "Bu ID allaqachon qo'shilgan."

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise forms.ValidationError("Ism majburiy.")
        return name

    def clean_chat_id(self):
        chat_id = self.cleaned_data.get("chat_id")
        if chat_id is None or abs(chat_id) < 1:
            raise forms.ValidationError("Telegram ID noto'g'ri.")
        if models.TelegramRecipient.objects.filter(chat_id=chat_id).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Bu ID allaqachon qo'shilgan.")
        if models.CustomerTelegram.objects.filter(chat_id=chat_id).exists():
            raise forms.ValidationError("Bu Telegram hisob haridorga ulangan")
        return chat_id


class CustomerNotifySwitchesForm(forms.ModelForm):
    """"5. Haridorlarga xabarlar" on the settings page: the four switches of the customer bot."""

    class Meta:
        model = models.TelegramSettings
        fields = ("notify_waybill_on_sale", "notify_payment", "notify_return", "notify_manual_debt")
        widgets = {name: forms.CheckboxInput(attrs={"class": "checkbox checkbox-sm"}) for name in fields}
