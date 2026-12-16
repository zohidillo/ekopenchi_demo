import base64
import json

from django.conf import settings
from django.core.validators import MaxLengthValidator
from django.db import models
from django.utils import timezone

import src.core.models.base as core_models
from src.core.models.customers import Customer
from src.core.models.settings import TelegramRecipient
from src.core.models.site import SiteWork, normalize_uz_phone, validate_uz_phone
from src.services.calculator import schema

COMMENT_MAX = 500
COMMENT_ERROR = "Izoh 500 belgidan oshmasin."


def encode_construction(data) -> str:
    """The ?m= value of static/js/calc-model.js encode(): URL-safe base64 of the compact JSON, without "=" padding."""
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


class SiteLead(core_models.BaseModel):
    """A "call me back" request from the public site: the calculator (with the visitor's construction), the home
    page's "Aloqa" form or a work page. Created only by src/services/site_leads.py:create_lead() (the anti-spam rules
    live there); the bot sends it to the recipients through SiteLeadDelivery. The raw IP is never stored."""

    class Source(models.TextChoices):
        CALCULATOR = "calculator", "Kalkulyator"
        CONTACT = "contact", "Aloqa (bosh sahifa)"
        WORK = "work", "Ish sahifasi"

    class Status(models.TextChoices):
        NEW = "new", "Yangi"
        CONTACTED = "contacted", "Bog'lanildi"
        AGREED = "agreed", "Kelishildi"
        REJECTED = "rejected", "Bekor qilindi"

    source = models.CharField(
        max_length=10,
        choices=Source.choices,
        verbose_name="Manba",
        help_text="Ariza qayerdan yuborilgan: kalkulyator, bosh sahifadagi \"Aloqa\" yoki ish sahifasi.",
    )
    work = models.ForeignKey(
        SiteWork,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leads",
        verbose_name="Ish",
        help_text="Ariza qaysi ish sahifasidan kelgani (faqat \"Ish sahifasi\" manbasida). Ish o'chirilsa, bo'sh qoladi.",
    )
    name = models.CharField(
        max_length=60,
        verbose_name="Ism",
        help_text="Tashrif buyuruvchi yozgan ism (2–60 harf).",
    )
    phone = models.CharField(
        max_length=20,
        validators=[validate_uz_phone],
        verbose_name="Telefon",
        help_text="Qo'ng'iroq qilinadigan raqam, +998901234567 ko'rinishida saqlanadi.",
    )
    comment = models.TextField(
        blank=True,
        default="",
        validators=[MaxLengthValidator(COMMENT_MAX, message=COMMENT_ERROR)],
        verbose_name="Izoh",
        help_text="Tashrif buyuruvchining izohi (ixtiyoriy, 500 belgigacha).",
    )
    construction = models.JSONField(
        null=True,
        blank=True,
        verbose_name="Chizma",
        help_text="Kalkulyatorda chizilgan konstruksiya (tekshirilgan JSON). Faqat \"Kalkulyator\" manbasida bo'ladi.",
    )
    construction_hash = models.CharField(
        max_length=64,
        blank=True,
        default="",
        verbose_name="Chizma izi",
        help_text="Texnik maydon: chizmaning SHA-256 izi — bir xil arizani qayta yuborishni aniqlash uchun.",
    )
    template_name = models.CharField(
        max_length=80,
        blank=True,
        default="",
        verbose_name="Tayyor model",
        help_text="Tashrif buyuruvchi qaysi tayyor modeldan boshlagani; bo'sh — noma'lum.",
    )
    estimate_price = models.DecimalField(
        max_digits=15,
        decimal_places=0,
        null=True,
        blank=True,
        verbose_name="Taxminiy narx (so'm)",
        help_text="Ariza paytida serverda qayta hisoblangan narx. Bo'sh — kalkulyator narxlari to'ldirilmagan edi.",
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.NEW,
        verbose_name="Holati",
        help_text="Yangi → Bog'lanildi → Kelishildi yoki Bekor qilindi. Botdagi tugmalar ham shu holatni o'zgartiradi.",
    )
    status_changed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Holat o'zgargan vaqt",
        help_text="Holat oxirgi marta qachon o'zgartirilgani.",
    )
    status_changed_by = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="Kim o'zgartirgan",
        help_text="Holatni o'zgartirgan xodim: CRM'dagi login yoki botdagi qabul qiluvchi ismi.",
    )
    admin_note = models.TextField(
        blank=True,
        default="",
        verbose_name="Ichki izoh",
        help_text="Faqat CRM'da ko'rinadi (masalan: ertaga o'lchashga boramiz). Saytda hech qachon ko'rsatilmaydi.",
    )
    customer = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="site_leads",
        verbose_name="Haridor",
        help_text="\"Haridor qilish\"dan keyin bog'langan haridor. Haridor o'chirilsa, bo'sh qoladi.",
    )
    ip_hash = models.CharField(
        max_length=64,
        db_index=True,
        verbose_name="IP izi",
        help_text="Texnik maydon: IP manzilning tuzli SHA-256 izi (IP o'zi saqlanmaydi) — faqat cheklovlar uchun.",
    )
    user_agent = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Brauzer",
        help_text="Arizani yuborgan brauzer nomi (200 belgigacha qisqartiriladi).",
    )

    class Meta:
        db_table = "site_leads"
        app_label = "core"
        ordering = ["-added_at", "-id"]
        verbose_name = "Saytdan ariza"
        verbose_name_plural = "Saytdan arizalar"
        indexes = [
            models.Index(fields=["status", "-added_at"], name="site_lead_status_idx"),
            models.Index(fields=["phone", "-added_at"], name="site_lead_phone_idx"),
            models.Index(fields=["ip_hash", "-added_at"], name="site_lead_ip_idx"),
            models.Index(fields=["construction_hash", "phone"], name="site_lead_duplicate_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(source="calculator", construction__isnull=False)
                           | (~models.Q(source="calculator") & models.Q(construction__isnull=True))),
                name="site_lead_construction_only_calculator",
                violation_error_message="Chizma faqat kalkulyatordan kelgan arizada bo'ladi (va unda albatta bo'ladi).",
            ),
            models.CheckConstraint(
                condition=models.Q(work__isnull=True) | models.Q(source="work"),
                name="site_lead_work_only_work_source",
                violation_error_message="Ish faqat \"Ish sahifasi\" manbali arizaga bog'lanadi.",
            ),
        ]

    def __str__(self):
        return f"Ariza #{self.pk} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        normalized = normalize_uz_phone(self.phone)
        if normalized:
            self.phone = normalized
        self.user_agent = (self.user_agent or "")[:200]
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        normalized = normalize_uz_phone(self.phone)
        if normalized:
            self.phone = normalized

    @property
    def kind_label(self):
        kind = (self.construction or {}).get("kind")
        return schema.KINDS.get(kind, "")

    @property
    def model_label(self):
        """The ready model's name, else the kind ("Eshik"); "" without a construction."""
        return self.template_name or self.kind_label

    def size_text(self):
        """"140 × 200 sm, 2 dona" of the construction; "" when there is none."""
        data = self.construction
        if not data:
            return ""
        return f"{schema.cm(data['width'])} × {schema.cm(data['height'])} sm, {data['qty']} dona"

    def crm_url(self):
        return f"{settings.CRM_SITE_URL}/site/leads/{self.pk}/"

    def calc_test_url(self):
        """"Sinab ko'rish" with this construction (the full price breakdown); "" without a construction."""
        if not self.construction:
            return ""
        return f"/site/calculator/test/?m={encode_construction(self.construction)}"

    def delivery_state(self):
        """(sent, total, problems) of the bot deliveries (prefetch "deliveries" first: no query per lead)."""
        rows = list(self.deliveries.all())
        sent = sum(row.status == SiteLeadDelivery.STATUS_SENT for row in rows)
        problems = sum(row.status in (SiteLeadDelivery.STATUS_FAILED, SiteLeadDelivery.STATUS_BLOCKED) for row in rows)
        return sent, len(rows), problems

    def set_status_fields(self, status, by_name):
        self.status = status
        self.status_changed_at = timezone.now()
        self.status_changed_by = (by_name or "")[:100]


class SiteLeadDelivery(core_models.BaseModel):
    """The bot's outbox of leads: one row per lead and recipient (the CustomerNotification pattern). create_lead()
    writes it in the lead's transaction, the bot process sends it (src/services/telegram_bot/site_lead_notify.py):
    offline / Telegram down keep it pending, a blocked chat fails only its own row, other errors retry with a
    growing pause up to MAX_ATTEMPTS. caption_dirty: the lead's status changed, the sent message is edited."""

    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_BLOCKED = "blocked"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Navbatda"),
        (STATUS_SENT, "Yuborildi"),
        (STATUS_FAILED, "Yuborilmadi"),
        (STATUS_BLOCKED, "Bloklangan"),
    )

    lead = models.ForeignKey(
        SiteLead,
        on_delete=models.CASCADE,
        related_name="deliveries",
        verbose_name="Ariza",
        help_text="Qaysi ariza yuboriladi. Ariza o'chirilsa, yuborishlar ham o'chadi.",
    )
    recipient = models.ForeignKey(
        TelegramRecipient,
        on_delete=models.CASCADE,
        related_name="lead_deliveries",
        verbose_name="Qabul qiluvchi",
        help_text="Ariza kimga yuboriladi (\"Saytdan arizalar keladi\" belgilangan xodim).",
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name="Holat",
        help_text="Navbatda — bot hali yubormagan (internet kelganda yuboradi); Yuborildi; Yuborilmadi — urinishlar "
                  "tugadi; Bloklangan — qabul qiluvchi botni bloklagan.",
    )
    attempts = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Urinishlar",
        help_text="Nechta muvaffaqiyatsiz urinish bo'lgani.",
    )
    next_attempt_at = models.DateTimeField(
        default=timezone.now,
        verbose_name="Keyingi urinish",
        help_text="Bot shu vaqtdan keyin yuboradi (xatodan keyin kutish vaqti o'sib boradi).",
    )
    sent_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Yuborilgan vaqt",
        help_text="Ariza botda qachon yuborilgani.",
    )
    last_error = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Oxirgi xato",
        help_text="Oxirgi urinishdagi xato matni. Bo'sh — xato yo'q.",
    )
    message_id = models.BigIntegerField(
        null=True,
        blank=True,
        verbose_name="Telegram xabar ID",
        help_text="Texnik maydon: holat o'zgarganda bot shu xabarni tahrirlaydi.",
    )
    caption_dirty = models.BooleanField(
        default=False,
        verbose_name="Tahrirlash kerak",
        help_text="Texnik maydon: ariza holati o'zgardi, yuborilgan xabar matni va tugmalari yangilanadi.",
    )

    class Meta:
        db_table = "site_lead_deliveries"
        app_label = "core"
        ordering = ["lead", "id"]
        verbose_name = "Ariza yuborilishi"
        verbose_name_plural = "Ariza yuborilishlari"
        constraints = [
            models.UniqueConstraint(fields=["lead", "recipient"], name="uniq_site_lead_delivery"),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="site_lead_delivery_due_idx"),
            models.Index(fields=["caption_dirty"], condition=models.Q(caption_dirty=True),
                         name="site_lead_delivery_dirty_idx"),
        ]

    def __str__(self):
        return f"Ariza #{self.lead_id} → {self.recipient_id} ({self.status})"
