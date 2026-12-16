from django.conf import settings
from django.db import models

import src.core.models.base as core_models


class TelegramSettings(core_models.BaseModel):
    """Single row (singleton_key = 1) holding the Telegram bot token. Read it through
    src/services/telegram.py:get_telegram_bot_token(); changed only on the "Sozlamalar -> Telegram" page."""

    singleton_key = models.PositiveSmallIntegerField(
        default=1,
        editable=False,
        verbose_name="Kalit",
        help_text="Texnik maydon: jadvalda faqat bitta qator bo'lishini ta'minlaydi.",
    )
    bot_token = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="Bot tokeni",
        help_text="BotFather bergan token. Saytda to'liq ko'rsatilmaydi.",
    )
    notify_waybill_on_sale = models.BooleanField(
        default=True,
        verbose_name="Sotuvda yuk xatini haridorga yuborish",
        help_text="Yoqiq bo'lsa, sotuv yakunlanganda yuk xati PDF'i botga ulangan haridorning Telegramiga o'zi yuboriladi.",
    )
    notify_payment = models.BooleanField(
        default=True,
        verbose_name="To'lov haqida xabar",
        help_text="Yoqiq bo'lsa, haridor qarzga to'lov qilganda unga summa va qolgan qarzi haqida xabar boradi.",
    )
    notify_return = models.BooleanField(
        default=True,
        verbose_name="Qaytarish haqida xabar",
        help_text="Yoqiq bo'lsa, qaytarish yakunlanganda haridorga qarzdan qancha ayirilgani haqida xabar boradi.",
    )
    notify_manual_debt = models.BooleanField(
        default=True,
        verbose_name="Qo'shimcha qarz haqida xabar",
        help_text="Yoqiq bo'lsa, haridorga qo'lda qarz yozilganda yoki bekor qilinganda xabar boradi.",
    )

    class Meta:
        db_table = "telegram_settings"
        app_label = "core"
        verbose_name = "Telegram sozlamalari"
        verbose_name_plural = "Telegram sozlamalari"
        constraints = [
            models.UniqueConstraint(fields=["singleton_key"], name="telegram_settings_singleton"),
            models.CheckConstraint(condition=models.Q(singleton_key=1), name="telegram_settings_key_is_1"),
        ]

    def __str__(self):
        return "Telegram sozlamalari" if self.bot_token else "Telegram sozlamalari (token kiritilmagan)"

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(singleton_key=1)
        return obj

    @property
    def masked_token(self):
        if not self.bot_token:
            return ""
        return f"{'•' * 8}{self.bot_token[-4:]}"


class TelegramRecipient(core_models.BaseModel):
    """Who receives the waybill PDF from the bot. Managed on the "Sozlamalar -> Telegram" page, never from .env."""

    name = models.CharField(
        max_length=100,
        verbose_name="Ism",
        help_text="Kimga yuboriladi (masalan: Ega, Sherik).",
    )
    chat_id = models.BigIntegerField(
        unique=True,
        verbose_name="Telegram ID",
        help_text="Qabul qiluvchining Telegram ID raqami. U avval botga /start yozgan bo'lishi shart.",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Faol",
        help_text="O'chirilgan bo'lsa, yuk xati unga yuborilmaydi.",
    )
    can_post_to_site = models.BooleanField(
        default=False,
        verbose_name="Saytga rasm joylay oladi",
        help_text="Yoqilsa, bu odam botga rasm yuborib saytga ish joylay oladi.",
    )
    receives_site_leads = models.BooleanField(
        default=False,
        verbose_name="Saytdan arizalar keladi",
        help_text="Yoqilsa, saytdan kelgan har bir ariza (chizma bilan) shu odamga botda yuboriladi.",
    )
    last_error = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Oxirgi xato",
        help_text="Botning shu qabul qiluvchiga oxirgi yuborishdagi xatosi (masalan: botni bloklagan). Bo'sh — xato yo'q.",
    )
    last_error_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Xato vaqti",
        help_text="Oxirgi xato qachon bo'lgani.",
    )
    last_ok_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Oxirgi muvaffaqiyat",
        help_text="Bot unga oxirgi marta qachon muvaffaqiyatli yubordi.",
    )

    class Meta:
        db_table = "telegram_recipients"
        app_label = "core"
        ordering = ["name", "id"]
        verbose_name = "Telegram qabul qiluvchi"
        verbose_name_plural = "Telegram qabul qiluvchilar"
        indexes = [models.Index(fields=["is_active"], name="tg_recipient_active_idx")]

    def __str__(self):
        return f"{self.name} ({self.chat_id})"


class TelegramBotState(core_models.BaseModel):
    """Single row (singleton_key = 1) written only by the bot process (python manage.py run_telegram_bot):
    the getUpdates offset, the heartbeat and the last loop-level problem shown on "Sozlamalar -> Telegram"."""

    singleton_key = models.PositiveSmallIntegerField(
        default=1,
        editable=False,
        verbose_name="Kalit",
        help_text="Texnik maydon: jadvalda faqat bitta qator bo'lishini ta'minlaydi.",
    )
    last_update_id = models.BigIntegerField(
        default=0,
        verbose_name="Oxirgi xabar raqami",
        help_text="Bot qayta ishga tushganda eski tugma bosishlarini qayta bajarmasligi uchun Telegram xabar raqami.",
    )
    last_seen_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Oxirgi faollik",
        help_text="Bot jarayoni oxirgi marta qachon ishlab turgani (har 30 soniyada yangilanadi).",
    )
    last_error = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Oxirgi xato",
        help_text="Bot jarayonidagi oxirgi muammo (token yo'q, internet yo'q va h.k.). Bo'sh — muammo yo'q.",
    )
    last_error_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Xato vaqti",
        help_text="Oxirgi muammo qachon bo'lgani.",
    )

    class Meta:
        db_table = "telegram_bot_state"
        app_label = "core"
        verbose_name = "Telegram bot holati"
        verbose_name_plural = "Telegram bot holati"
        constraints = [
            models.UniqueConstraint(fields=["singleton_key"], name="telegram_bot_state_singleton"),
            models.CheckConstraint(condition=models.Q(singleton_key=1), name="telegram_bot_state_key_is_1"),
        ]

    def __str__(self):
        return "Telegram bot holati"

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(singleton_key=1)
        return obj


class DailyReportDelivery(core_models.BaseModel):
    """One daily report for one recipient. Created by the bot after DAILY_REPORT_TIME (and for missed days after
    the laptop was off), sent by the bot; the unique pair (date, recipient) keeps a report from being sent twice."""

    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Kutilmoqda"),
        (STATUS_SENT, "Yuborildi"),
        (STATUS_FAILED, "Yuborilmadi"),
    )

    report_date = models.DateField(
        verbose_name="Hisobot sanasi",
        help_text="Qaysi kun uchun hisobot (Toshkent vaqti).",
    )
    recipient = models.ForeignKey(
        TelegramRecipient,
        on_delete=models.CASCADE,
        related_name="report_deliveries",
        verbose_name="Qabul qiluvchi",
        help_text="Hisobot kimga yuboriladi.",
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name="Holat",
        help_text="Kutilmoqda — hali yuborilmagan (qayta urinadi); Yuborildi; Yuborilmadi — butunlay (masalan, botni bloklagan).",
    )
    attempts = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Urinishlar",
        help_text="Nechta muvaffaqiyatsiz urinish bo'lgani.",
    )
    last_error = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Oxirgi xato",
        help_text="Oxirgi urinishdagi xato matni.",
    )
    sent_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Yuborilgan vaqt",
        help_text="Hisobot qachon yuborilgani.",
    )

    class Meta:
        db_table = "daily_report_deliveries"
        app_label = "core"
        ordering = ["-report_date"]
        verbose_name = "Kunlik hisobot yuborilishi"
        verbose_name_plural = "Kunlik hisobot yuborilishlari"
        constraints = [
            models.UniqueConstraint(fields=["report_date", "recipient"], name="uniq_daily_report_per_recipient"),
        ]
        indexes = [models.Index(fields=["status", "report_date"], name="daily_report_status_date_idx")]

    def __str__(self):
        return f"{self.report_date:%d.%m.%Y} — {self.recipient_id} ({self.status})"


class CustomerTelegram(models.Model):
    """One linked Telegram account of a customer (one account <-> one customer). Created only by staff on the
    "Telegram so'rovlar" page or the customer page (src/services/telegram_bot/linking.py); the bot shows the
    customer menu to this chat_id and only this customer's data."""

    customer = models.OneToOneField(
        "core.Customer",
        on_delete=models.CASCADE,
        related_name="telegram",
        verbose_name="Haridor",
        help_text="Qaysi haridorga ulangan. Haridor o'chirilsa, ulanish ham o'chadi.",
    )
    chat_id = models.BigIntegerField(
        unique=True,
        verbose_name="Telegram ID",
        help_text="Haridorning Telegram ID raqami (bot unga shu raqam bo'yicha yozadi).",
    )
    tg_name = models.CharField(
        max_length=150,
        blank=True,
        default="",
        verbose_name="Telegramdagi ismi",
        help_text="Ulash paytida Telegram ko'rsatgan ism (xodim hisobni tanishi uchun).",
    )
    tg_username = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name="Telegram username",
        help_text="Ulash paytidagi @username (bo'lmasligi mumkin).",
    )
    linked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Kim ulagan",
        help_text="Haridorni botga ulagan xodim.",
    )
    linked_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Ulangan vaqt",
        help_text="Haridor botga qachon ulangani.",
    )
    is_blocked = models.BooleanField(
        default=False,
        verbose_name="Botni bloklagan",
        help_text="Telegram \"bloklangan\" yoki \"chat topilmadi\" deb javob berganda belgilanadi; haridor botga qayta yozsa o'zi olib tashlanadi.",
    )
    last_error = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Oxirgi xato",
        help_text="Haridorga oxirgi yuborishdagi xato matni. Bo'sh — xato yo'q.",
    )
    last_error_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Xato vaqti",
        help_text="Oxirgi xato qachon bo'lgani.",
    )
    last_ok_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Oxirgi muvaffaqiyat",
        help_text="Bot haridorga oxirgi marta qachon muvaffaqiyatli yubordi.",
    )

    class Meta:
        db_table = "customer_telegram"
        app_label = "core"
        verbose_name = "Haridor Telegrami"
        verbose_name_plural = "Haridorlar Telegrami"
        indexes = [models.Index(fields=["is_blocked"], name="customer_tg_blocked_idx")]

    def __str__(self):
        return f"Haridor #{self.customer_id} ({self.chat_id})"


class TelegramLinkRequest(models.Model):
    """A /start (or the shared phone number) from a chat the bot does not know yet. Staff link it to a customer
    on the "Telegram so'rovlar" page; nothing of the shop's data is shown to the chat before that."""

    STATUS_PENDING = "pending"
    STATUS_LINKED = "linked"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Kutilmoqda"),
        (STATUS_LINKED, "Ulangan"),
        (STATUS_REJECTED, "Rad etilgan"),
    )

    chat_id = models.BigIntegerField(
        unique=True,
        verbose_name="Telegram ID",
        help_text="So'rov yuborgan Telegram hisobning ID raqami.",
    )
    tg_name = models.CharField(
        max_length=150,
        blank=True,
        default="",
        verbose_name="Telegramdagi ismi",
        help_text="Telegram ko'rsatgan ism va familiya.",
    )
    tg_username = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name="Telegram username",
        help_text="@username (bo'lmasligi mumkin).",
    )
    phone = models.CharField(
        max_length=20,
        blank=True,
        default="",
        verbose_name="Telefon",
        help_text="Tugma orqali yuborilgan telefon raqami, faqat raqamlar.",
    )
    phone_verified = models.BooleanField(
        default=False,
        verbose_name="Telefon tasdiqlangan",
        help_text="Raqam shu hisobning o'ziniki (Telegram kontaktidagi foydalanuvchi = yuborgan odam).",
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name="Holat",
        help_text="Kutilmoqda — xodim hali ulamagan; Ulangan — haridorga ulandi; Rad etilgan — xodim rad etgan.",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Yaratilgan vaqt",
        help_text="Birinchi /start vaqti.",
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="O'zgargan vaqt",
        help_text="Oxirgi /start, telefon yoki holat o'zgarishi vaqti.",
    )

    class Meta:
        db_table = "telegram_link_requests"
        app_label = "core"
        ordering = ["-updated_at", "-id"]
        verbose_name = "Telegram ulanish so'rovi"
        verbose_name_plural = "Telegram ulanish so'rovlari"
        indexes = [models.Index(fields=["status", "-updated_at"], name="tg_link_request_status_idx")]

    def __str__(self):
        return f"So'rov {self.chat_id} ({self.status})"


class CustomerNotification(models.Model):
    """Outgoing queue of the customer bot: waybill PDFs and debt-change messages. The text is rendered when the
    event happens (inside its transaction), so a message sent late still shows the numbers of that moment.
    The bot process sends pending rows (src/services/telegram_bot/customer_notify.py)."""

    KIND_WAYBILL = "waybill"
    KIND_PAYMENT = "payment"
    KIND_RETURN = "return"
    KIND_MANUAL_DEBT = "manual_debt"
    KIND_LINKED = "linked"
    KIND_CHOICES = (
        (KIND_WAYBILL, "Yuk xati"),
        (KIND_PAYMENT, "To'lov"),
        (KIND_RETURN, "Qaytarish"),
        (KIND_MANUAL_DEBT, "Qo'shimcha qarz"),
        (KIND_LINKED, "Ulanish"),
    )
    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Navbatda"),
        (STATUS_SENT, "Yuborildi"),
        (STATUS_FAILED, "Yuborilmadi"),
    )

    customer = models.ForeignKey(
        "core.Customer",
        on_delete=models.CASCADE,
        related_name="telegram_notifications",
        verbose_name="Haridor",
        help_text="Xabar kimga yuboriladi.",
    )
    kind = models.CharField(
        max_length=12,
        choices=KIND_CHOICES,
        verbose_name="Turi",
        help_text="Yuk xati, to'lov, qaytarish, qo'shimcha qarz yoki ulanish xabari.",
    )
    doc_order = models.ForeignKey(
        "documents.DocOrder",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="telegram_notifications",
        verbose_name="Sotuv",
        help_text="Yuk xati qaysi sotuvniki (faqat \"Yuk xati\" turida).",
    )
    text = models.TextField(
        blank=True,
        default="",
        verbose_name="Matn",
        help_text="Voqea paytida tayyorlangan matn (yuk xatida — PDF ostidagi izoh).",
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name="Holat",
        help_text="Navbatda — bot hali yubormagan (internet kelganda yuboradi); Yuborildi; Yuborilmadi — butunlay.",
    )
    attempts = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Urinishlar",
        help_text="Nechta muvaffaqiyatsiz urinish bo'lgani.",
    )
    last_error = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Oxirgi xato",
        help_text="Oxirgi urinishdagi xato matni.",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Yaratilgan vaqt",
        help_text="Xabar navbatga qo'yilgan vaqt.",
    )
    sent_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Yuborilgan vaqt",
        help_text="Xabar haridorga qachon yuborilgani.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Kim yuborgan",
        help_text="\"Telegramga yuborish\" tugmasini bosgan xodim; avtomatik xabarlarda bo'sh.",
    )

    class Meta:
        db_table = "customer_notifications"
        app_label = "core"
        ordering = ["-created_at", "-id"]
        verbose_name = "Haridorga Telegram xabari"
        verbose_name_plural = "Haridorlarga Telegram xabarlari"
        indexes = [
            models.Index(fields=["status", "created_at"], name="customer_notif_status_idx"),
            models.Index(fields=["customer", "-created_at"], name="customer_notif_customer_idx"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} — haridor #{self.customer_id} ({self.status})"
