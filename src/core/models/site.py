import re
from decimal import Decimal
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

import src.core.models.base as core_models
from src.core.storage import public_storage

PHONE_RE = re.compile(r"^\+998\d{9}$")
TELEGRAM_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{5,32}$")
# o', g' and the other apostrophes of Uzbek Latin: "Qo'ng'iroq" -> "qongiroq", not "qo-ng-iroq"
APOSTROPHES = re.compile(r"['`ʻʼ‘’]")
MAP_HOSTS = ("yandex.uz", "yandex.ru", "yandex.com", "google.com", "google.uz", "goo.gl")

PHONE_ERROR = "Telefon raqamini +998901234567 ko'rinishida kiriting (+998 va 9 ta raqam)."
TELEGRAM_ERROR = "Telegram username 5–32 ta lotin harfi, raqam yoki _ bo'lsin (masalan: ekopenchi_usta), @ belgisiz."
INSTAGRAM_ERROR = "Instagram sahifangiz havolasini kiriting (masalan: https://instagram.com/ekopenchi)."
MAP_ERROR = "Yandex yoki Google xaritadagi joy havolasini kiriting (xaritada \"Ulashish\" tugmasidan nusxalang)."
PRICE_ERROR = "Narx 0 dan katta bo'lsin. Narx bo'lmasa, maydonni bo'sh qoldiring."
DEFAULT_WORK_TITLE = "Bajarilgan ish"
DEFAULT_CALC_NOTE = "Narx taxminiy. Olib borish va o'rnatish narxi kirmaydi. Aniq narx uchun qo'ng'iroq qiling:"
DEFAULT_HERO_TITLE = "Issiq va jim uy — Andijonda"
FAQ_LINE_ERROR = "{line}-qatorda savol yoki javob bo'sh. \"Savol? | Javob.\" ko'rinishida yozing."
DEFAULT_LEAD_SUCCESS_TEXT = "Rahmat! Arizangiz qabul qilindi. Usta tez orada siz bilan bog'lanadi."
CALC_LIMITS_ERROR = "Eng kichik tomon eng katta en va bo'ydan kichik bo'lsin."


def normalize_uz_phone(value):
    """"+998 90 000-00-00", "998900000000", "90 000 00 00" -> "+998900000000"; "" stays "". Anything else: None."""
    if not (value or "").strip():
        return ""
    digits = re.sub(r"\D", "", value)
    if len(digits) == 9:
        digits = "998" + digits
    phone = "+" + digits
    return phone if PHONE_RE.match(phone) else None


def validate_uz_phone(value):
    if normalize_uz_phone(value) is None:
        raise ValidationError(PHONE_ERROR, code="phone")


def normalize_telegram_username(value):
    value = (value or "").strip()
    for prefix in ("https://t.me/", "http://t.me/", "t.me/", "@"):
        if value.lower().startswith(prefix):
            value = value[len(prefix):]
    return value.strip("/")


def validate_telegram_username(value):
    value = normalize_telegram_username(value)
    if value and not TELEGRAM_USERNAME_RE.match(value):
        raise ValidationError(TELEGRAM_ERROR, code="telegram_username")


def _host(url):
    return (urlsplit(url or "").hostname or "").lower()


def validate_instagram_url(value):
    host = _host(value)
    if value and host != "instagram.com" and not host.endswith(".instagram.com"):
        raise ValidationError(INSTAGRAM_ERROR, code="instagram_url")


def validate_map_url(value):
    host = _host(value)
    if value and not any(host == allowed or host.endswith("." + allowed) for allowed in MAP_HOSTS):
        raise ValidationError(MAP_ERROR, code="map_url")


def work_slug(title):
    return slugify(APOSTROPHES.sub("", title or ""))[:140].strip("-") or "ish"


class SiteSettings(core_models.BaseModel):
    """Single row (singleton_key = 1, the TelegramSettings pattern) with everything the public site shows about the
    business. Read it through SiteSettings.get_solo(request); changed only on "Sayt -> Sayt sozlamalari".
    No indexes: the table always has exactly one row."""

    singleton_key = models.PositiveSmallIntegerField(
        default=1,
        editable=False,
        verbose_name="Kalit",
        help_text="Texnik maydon: jadvalda faqat bitta qator bo'lishini ta'minlaydi.",
    )
    company_name = models.CharField(
        max_length=100,
        default="Ekopenchi",
        verbose_name="Kompaniya nomi",
        help_text="Saytning yuqorisida va sarlavhalarda ko'rinadi.",
    )
    tagline = models.CharField(
        max_length=160,
        blank=True,
        default="Plastik deraza, eshik va balkonlar — Andijonda",
        verbose_name="Qisqa shior",
        help_text="Nomi ostidagi bir qator: nima qilasiz va qayerda (masalan: Plastik deraza, eshik va balkonlar — Andijonda).",
    )
    about = models.TextField(
        blank=True,
        default="",
        verbose_name="Biz haqimizda",
        help_text="\"Biz haqimizda\" bo'limi matni: tajriba, kafolat, ish uslubi.",
    )
    services_text = models.TextField(
        blank=True,
        default="",
        verbose_name="Xizmatlar",
        help_text="Har bir xizmat alohida qatorda (masalan: Plastik deraza o'rnatish). Saytda ro'yxat bo'lib chiqadi.",
    )
    phone_1 = models.CharField(
        max_length=20,
        validators=[validate_uz_phone],
        verbose_name="Asosiy telefon",
        help_text="\"Qo'ng'iroq qilish\" tugmasi shu raqamga. +998901234567 ko'rinishida saqlanadi.",
    )
    phone_2 = models.CharField(
        max_length=20,
        blank=True,
        default="",
        validators=[validate_uz_phone],
        verbose_name="Qo'shimcha telefon",
        help_text="Ixtiyoriy. \"Aloqa\" bo'limida ko'rinadi.",
    )
    phone_3 = models.CharField(
        max_length=20,
        blank=True,
        default="",
        validators=[validate_uz_phone],
        verbose_name="Uchinchi telefon",
        help_text="Ixtiyoriy. \"Aloqa\" bo'limida ko'rinadi.",
    )
    telegram_username = models.CharField(
        max_length=32,
        blank=True,
        default="",
        validators=[validate_telegram_username],
        verbose_name="Telegram username",
        help_text="Ustaning Telegram username'i, @ belgisiz (masalan: ekopenchi_usta). \"Telegram\" tugmasi shunga ochiladi.",
    )
    instagram_url = models.URLField(
        blank=True,
        default="",
        validators=[validate_instagram_url],
        verbose_name="Instagram havolasi",
        help_text="Ixtiyoriy. Instagram sahifasining to'liq havolasi.",
    )
    address = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Manzil",
        help_text="Ustaxona yoki ofis manzili (masalan: Andijon shahri, Bobur shoh ko'chasi 1).",
    )
    map_url = models.URLField(
        blank=True,
        default="",
        validators=[validate_map_url],
        verbose_name="Xarita havolasi",
        help_text="Yandex yoki Google xaritadagi joy havolasi. \"Xaritada ochish\" tugmasi shunga ochiladi.",
    )
    working_hours = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="Ish vaqti",
        help_text="Masalan: Har kuni 8:00–20:00.",
    )
    show_work_prices = models.BooleanField(
        default=False,
        verbose_name="Ishlar narxini saytda ko'rsatish",
        help_text="O'chiq bo'lsa, saytda hech qanday narx ko'rinmaydi. Yoqilsa, faqat narxi kiritilgan ishlarda ko'rinadi.",
    )
    seo_title = models.CharField(
        max_length=70,
        blank=True,
        default="",
        verbose_name="SEO sarlavha",
        help_text="Google natijasidagi sarlavha (70 belgigacha). Bo'sh bo'lsa: \"Kompaniya nomi — shior\".",
    )
    seo_description = models.CharField(
        max_length=160,
        blank=True,
        default="",
        verbose_name="SEO tavsif",
        help_text="Google natijasidagi sarlavha ostidagi 1–2 gap (160 belgigacha). Bo'sh bo'lsa: shior.",
    )
    is_site_enabled = models.BooleanField(
        default=True,
        verbose_name="Sayt ochiq",
        help_text="O'chirilsa, saytning hamma sahifasi \"Sayt vaqtincha yopiq\" deb ko'rsatadi (CRM ishlayveradi).",
    )

    calc_enabled = models.BooleanField(
        default=False,
        verbose_name="Kalkulyator yoqilgan",
        help_text="Materiallar narxi to'ldirilgach yoqing.",
    )
    calc_markup_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("30"),
        validators=[MinValueValidator(0, message="Ustama 0 dan kam bo'lmasin."),
                    MaxValueValidator(300, message="Ustama 300 foizdan oshmasin.")],
        verbose_name="Ustama, %",
        help_text="Materiallar tannarxiga qo'shiladigan foiz (masalan 30). Saytda faqat yakuniy narx ko'rinadi.",
    )
    calc_round_to = models.PositiveIntegerField(
        default=10000,
        validators=[MinValueValidator(1, message="Yaxlitlash kamida 1 so'm bo'lsin."),
                    MaxValueValidator(1_000_000, message="Yaxlitlash 1 000 000 so'mdan oshmasin.")],
        verbose_name="Yaxlitlash, so'm",
        help_text="Narx shu songa yaxlitlanadi (yuqoriga).",
    )
    calc_note = models.TextField(
        default=DEFAULT_CALC_NOTE,
        verbose_name="Narx ostidagi izoh",
        help_text="Taxminiy narx ostida chiqadigan matn; undan keyin telefon raqamlari ko'rsatiladi.",
    )
    calc_phone = models.CharField(
        max_length=20,
        blank=True,
        default="",
        validators=[validate_uz_phone],
        verbose_name="Kalkulyator telefoni",
        help_text="Bo'sh bo'lsa, sayt telefonlari ko'rsatiladi.",
    )
    calc_min_side_mm = models.PositiveIntegerField(
        default=300,
        validators=[MinValueValidator(100, message="Eng kichik tomon kamida 100 mm bo'lsin.")],
        verbose_name="Eng kichik en/bo'y, mm",
        help_text="Tashrif buyuruvchi kirita oladigan eng kichik en va bo'y (millimetrda; 300 = 30 sm).",
    )
    calc_max_width_mm = models.PositiveIntegerField(
        default=3500,
        validators=[MaxValueValidator(6000, message="Eng katta en 6000 mm dan oshmasin.")],
        verbose_name="Eng katta en, mm",
        help_text="Tashrif buyuruvchi kirita oladigan eng katta en (millimetrda; 3500 = 350 sm).",
    )
    calc_max_height_mm = models.PositiveIntegerField(
        default=2800,
        validators=[MaxValueValidator(6000, message="Eng katta bo'y 6000 mm dan oshmasin.")],
        verbose_name="Eng katta bo'y, mm",
        help_text="Tashrif buyuruvchi kirita oladigan eng katta bo'y (millimetrda; 2800 = 280 sm).",
    )
    calc_min_leaf_mm = models.PositiveIntegerField(
        default=300,
        validators=[MinValueValidator(100, message="Eng kichik bo'lak kamida 100 mm bo'lsin.")],
        verbose_name="Eng kichik bo'lak, mm",
        help_text="Har bir bo'lak (tabaqa, oyna) eni va bo'yi kamida shuncha bo'ladi (millimetrda).",
    )
    calc_glass_inset_mm = models.PositiveSmallIntegerField(
        default=50,
        validators=[MaxValueValidator(200, message="Profil eni 200 mm dan oshmasin.")],
        verbose_name="Oyna chegarasi, mm",
        help_text="Oyna o'lchami bo'lak o'lchamidan har tomondan shuncha kichik hisoblanadi (profil eni).",
    )

    hero_title = models.CharField(
        max_length=90,
        blank=True,
        default="",
        verbose_name="Bosh sarlavha",
        help_text="Bosh sarlavha. Bo'sh bo'lsa: 'Issiq va jim uy — Andijonda'. Oxirgi so'zi rangli bo'lib chiqadi.",
    )
    hero_work = models.ForeignKey(
        "core.SiteWork",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Bosh rasm",
        help_text="Bosh qismdagi katta rasm. Bo'sh bo'lsa, eng so'nggi ish rasmi olinadi.",
    )
    years_experience = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1, message="Tajriba kamida 1 yil bo'lsin."),
                    MaxValueValidator(60, message="Tajriba 60 yildan oshmasin.")],
        verbose_name="Tajriba, yil",
        help_text="Necha yildan beri ishlaysiz (1–60). Bo'sh bo'lsa, saytda ko'rinmaydi.",
    )
    projects_count = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MaxValueValidator(1_000_000, message="Ob'ektlar soni juda katta: 1 000 000 dan oshmasin.")],
        verbose_name="Bajarilgan ob'ektlar",
        help_text="Taxminan nechta ob'ekt. Saytda '500+' ko'rinishida chiqadi.",
    )
    warranty_years = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1, message="Kafolat kamida 1 yil bo'lsin."),
                    MaxValueValidator(30, message="Kafolat 30 yildan oshmasin.")],
        verbose_name="Kafolat, yil",
        help_text="Necha yil kafolat berasiz (1–30). Bo'sh bo'lsa, saytda ko'rinmaydi.",
    )
    free_measure = models.BooleanField(
        default=True,
        verbose_name="Bepul o'lchov",
        help_text="Yoqilsa: 'O'lchovga bepul boramiz' belgisi ko'rinadi.",
    )
    faq_text = models.TextField(
        blank=True,
        default="",
        verbose_name="Savol-javoblar",
        help_text="Har bir savol-javob alohida qatorda: Savol? | Javob.",
    )

    leads_enabled = models.BooleanField(
        default=True,
        verbose_name="Saytda ariza formasi",
        help_text="O'chirilsa, formalar yashiriladi, faqat telefon tugmalari qoladi.",
    )
    lead_success_text = models.TextField(
        default=DEFAULT_LEAD_SUCCESS_TEXT,
        verbose_name="Ariza qabul qilinganda matn",
        help_text="Tashrif buyuruvchi arizani yuborgandan keyin ko'radigan matn.",
    )

    class Meta:
        db_table = "site_settings"
        app_label = "core"
        ordering = ["singleton_key"]
        verbose_name = "Sayt sozlamalari"
        verbose_name_plural = "Sayt sozlamalari"
        constraints = [
            models.UniqueConstraint(fields=["singleton_key"], name="site_settings_singleton"),
            models.CheckConstraint(condition=models.Q(singleton_key=1), name="site_settings_key_is_1"),
            models.CheckConstraint(
                condition=models.Q(calc_min_side_mm__lt=models.F("calc_max_width_mm"))
                & models.Q(calc_min_side_mm__lt=models.F("calc_max_height_mm")),
                name="site_settings_calc_min_lt_max",
                violation_error_message=CALC_LIMITS_ERROR,
            ),
            models.CheckConstraint(condition=models.Q(calc_round_to__gte=1), name="site_settings_calc_round_to_gte_1",
                                   violation_error_message="Yaxlitlash kamida 1 so'm bo'lsin."),
        ]

    def __str__(self):
        return "Sayt sozlamalari"

    REQUEST_CACHE_ATTR = "_site_settings"

    @classmethod
    def get_solo(cls, request=None):
        """The one row (created with the defaults when missing). With a request it is read once per request."""
        cached = getattr(request, cls.REQUEST_CACHE_ATTR, None) if request is not None else None
        if cached is not None:
            return cached
        obj, _ = cls.objects.get_or_create(singleton_key=1)
        if request is not None:
            setattr(request, cls.REQUEST_CACHE_ATTR, obj)
        return obj

    def normalize(self):
        for name in ("phone_1", "phone_2", "phone_3"):
            normalized = normalize_uz_phone(getattr(self, name))
            if normalized is not None:
                setattr(self, name, normalized)
        self.telegram_username = normalize_telegram_username(self.telegram_username)
        normalized = normalize_uz_phone(self.calc_phone)
        if normalized is not None:
            self.calc_phone = normalized

    def clean(self):
        super().clean()
        self.normalize()
        errors = [FAQ_LINE_ERROR.format(line=number) for number, question, answer in self._faq_lines()
                  if not question or not answer]
        if errors:
            raise ValidationError({"faq_text": errors})

    def _faq_lines(self):
        """(line number, question, answer) of every line of faq_text that has a "|"."""
        for number, line in enumerate((self.faq_text or "").splitlines(), start=1):
            if "|" in line:
                question, _, answer = line.partition("|")
                yield number, question.strip(), answer.strip()

    def faq_items(self):
        """[(question, answer)] of the "Savol? | Javob." lines; lines without "|" (and incomplete ones) are left out."""
        return [(question, answer) for _number, question, answer in self._faq_lines() if question and answer]

    @property
    def stats_shown(self):
        """The trust block appears when any of its numbers is set (free_measure alone does not make a block)."""
        return any(value for value in (self.years_experience, self.projects_count, self.warranty_years))

    @property
    def hero_words(self):
        """The hero title's words (the template staggers them and colours the last one)."""
        return (self.hero_title or DEFAULT_HERO_TITLE).split()

    @property
    def hero_title_parts(self):
        """(start, last word) of the hero title: the template colours the last word."""
        title = " ".join((self.hero_title or DEFAULT_HERO_TITLE).split())
        start, _, last = title.rpartition(" ")
        return (start, last) if start else ("", title)

    def save(self, *args, **kwargs):
        self.singleton_key = 1
        self.normalize()
        super().save(*args, **kwargs)

    @property
    def phones(self):
        return [phone for phone in (self.phone_1, self.phone_2, self.phone_3) if phone]

    @property
    def calc_phones(self):
        """The phones under the calculator's price: its own phone, else the site's."""
        return [self.calc_phone] if self.calc_phone else self.phones

    @property
    def services(self):
        return [line.strip(" -•\t") for line in self.services_text.splitlines() if line.strip(" -•\t")]

    SERVICE_ICONS = (("deraza", "window"), ("eshik", "door"), ("balkon", "balcony"), ("lodji", "balcony"))

    @property
    def service_items(self):
        """[(text, icon)]: the icon of the first category word found in the line (window, door, balcony), else check."""
        items = []
        for text in self.services:
            lower = text.lower()
            items.append((text, next((icon for word, icon in self.SERVICE_ICONS if word in lower), "check")))
        return items

    @property
    def telegram_url(self):
        return f"https://t.me/{self.telegram_username}" if self.telegram_username else ""

    @property
    def page_title(self):
        if self.seo_title:
            return self.seo_title
        return f"{self.company_name} — {self.tagline}" if self.tagline else self.company_name

    @property
    def page_description(self):
        return self.seo_description or self.tagline


class SiteWork(core_models.BaseModel):
    """One finished job shown on the public site (/ishlar/<id>-<slug>/): a title, photos (SiteWorkPhoto) and an
    optional price. Posted by the usta through the bot (source "bot") or added in the CRM (source "web")."""

    class Category(models.TextChoices):
        WINDOW = "window", "Deraza"
        DOOR = "door", "Eshik"
        BALCONY = "balcony", "Balkon"
        OTHER = "other", "Boshqa"

    class Source(models.TextChoices):
        BOT = "bot", "Telegram bot"
        WEB = "web", "CRM"

    title = models.CharField(
        max_length=120,
        default=DEFAULT_WORK_TITLE,
        verbose_name="Sarlavha",
        help_text="Ish nomi (masalan: 3 xonali uyga oq deraza). Botda — rasm izohining birinchi qatori.",
    )
    slug = models.SlugField(
        max_length=140,
        allow_unicode=False,
        editable=False,
        verbose_name="Havola nomi",
        help_text="Sarlavhadan o'zi yasaladi (havoladagi so'zlar). Havolada ish raqami ham bor, shuning uchun takrorlanishi mumkin.",
    )
    description = models.TextField(
        blank=True,
        default="",
        verbose_name="Tavsif",
        help_text="Ish haqida batafsil: profil, rang, o'lcham, manzil (ixtiyoriy). Botda — izohning qolgan qatorlari.",
    )
    category = models.CharField(
        max_length=10,
        choices=Category.choices,
        default=Category.OTHER,
        verbose_name="Turi",
        help_text="Saytdagi filtr: Deraza, Eshik, Balkon yoki Boshqa.",
    )
    price = models.DecimalField(
        max_digits=14,
        decimal_places=0,
        null=True,
        blank=True,
        validators=[MinValueValidator(1, message=PRICE_ERROR)],
        verbose_name="Narx (so'm)",
        help_text="Ixtiyoriy. Saytda faqat sozlamada yoqilganda ko'rinadi.",
    )
    is_published = models.BooleanField(
        default=True,
        verbose_name="Saytda ko'rinadi",
        help_text="O'chirilsa, ish saytdan yashiriladi (o'chirilmaydi, keyin qayta yoqish mumkin).",
    )
    published_at = models.DateTimeField(
        default=timezone.now,
        verbose_name="Joylangan vaqt",
        help_text="Saytda yangi ishlar birinchi turadi; tartibni o'zgartirish uchun shu sanani o'zgartiring.",
    )
    source = models.CharField(
        max_length=3,
        choices=Source.choices,
        default=Source.WEB,
        verbose_name="Qayerdan",
        help_text="Telegram bot orqali yoki CRM'da qo'shilgan.",
    )
    author_chat_id = models.BigIntegerField(
        null=True,
        blank=True,
        verbose_name="Joylagan Telegram ID",
        help_text="Botga rasm yuborgan odamning Telegram ID raqami. Saytda hech qachon ko'rsatilmaydi.",
    )
    telegram_media_group_id = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="Telegram albom ID",
        help_text="Texnik maydon: bitta albomdagi rasmlar bitta ishga tushishi uchun.",
    )
    bot_reply_message_id = models.BigIntegerField(
        null=True,
        blank=True,
        verbose_name="Bot javobi ID",
        help_text="Texnik maydon: albomning keyingi rasmlari kelganda bot shu xabardagi rasm sonini yangilaydi.",
    )

    class Meta:
        db_table = "site_works"
        app_label = "core"
        ordering = ["-published_at", "-id"]
        verbose_name = "Saytdagi ish"
        verbose_name_plural = "Saytdagi ishlar"
        indexes = [
            models.Index(fields=["is_published", "-published_at"], name="site_work_published_idx"),
            models.Index(fields=["category", "is_published", "-published_at"], name="site_work_category_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["author_chat_id", "telegram_media_group_id"],
                condition=models.Q(telegram_media_group_id__isnull=False),
                name="uniq_site_work_album",
            ),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        self.title = (self.title or "").strip()[:120] or DEFAULT_WORK_TITLE
        self.slug = work_slug(self.title)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "title" in update_fields:
            kwargs["update_fields"] = set(update_fields) | {"slug"}
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return f"/ishlar/{self.pk}-{self.slug}/"

    def attach_site(self, site):
        """Gives public_price the SiteSettings already loaded by the page (no query per row)."""
        self._site_settings = site
        return self

    @property
    def public_price(self):
        """The price only when SiteSettings.show_work_prices is on (attach_site first); otherwise None."""
        site = getattr(self, "_site_settings", None)
        if site is None or not site.show_work_prices:
            return None
        return self.price

    @property
    def cover(self):
        """The cover photo from Prefetch("photos", ..., to_attr="cover_photos") or the prefetched photos."""
        covers = getattr(self, "cover_photos", None)
        if covers is not None:
            return covers[0] if covers else None
        photos = list(self.photos.all())
        return next((photo for photo in photos if photo.is_cover), photos[0] if photos else None)


class SiteWorkPhoto(core_models.BaseModel):
    """One photo of a work in three WebP sizes (re-encoded by src/services/site_images.py: no EXIF, no GPS, random
    file names). The files are deleted with the row (src/core/signals/site.py)."""

    work = models.ForeignKey(
        SiteWork,
        on_delete=models.CASCADE,
        related_name="photos",
        verbose_name="Ish",
        help_text="Rasm qaysi ishga tegishli. Ish o'chirilsa, rasmlari ham o'chadi.",
    )
    image_large = models.ImageField(
        storage=public_storage,
        upload_to="works/%Y/%m/",
        max_length=200,
        verbose_name="Katta rasm",
        help_text="Uzun tomoni 1600 px gacha (WebP): rasm kattalashtirib ko'rilganda.",
    )
    image_medium = models.ImageField(
        storage=public_storage,
        upload_to="works/%Y/%m/",
        max_length=200,
        verbose_name="O'rta rasm",
        help_text="Uzun tomoni 900 px gacha (WebP): ish sahifasi va katta ekranlar uchun.",
    )
    image_small = models.ImageField(
        storage=public_storage,
        upload_to="works/%Y/%m/",
        max_length=200,
        verbose_name="Kichik rasm",
        help_text="Uzun tomoni 480 px gacha (WebP): telefondagi ro'yxat va CRM jadvali uchun.",
    )
    width = models.PositiveIntegerField(
        verbose_name="Eni (px)",
        help_text="Katta rasmning eni: sahifa yuklanayotganda joy oldindan ajratilishi uchun.",
    )
    height = models.PositiveIntegerField(
        verbose_name="Bo'yi (px)",
        help_text="Katta rasmning bo'yi: sahifa yuklanayotganda joy oldindan ajratilishi uchun.",
    )
    position = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Tartib",
        help_text="Ish sahifasida rasmlar shu tartibda turadi (kichigi birinchi).",
    )
    is_cover = models.BooleanField(
        default=False,
        verbose_name="Muqova",
        help_text="Ro'yxatda ko'rinadigan asosiy rasm. Har bir ishda faqat bitta.",
    )
    telegram_file_unique_id = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        verbose_name="Telegram fayl ID",
        help_text="Texnik maydon: botga bir xil rasm qayta kelsa, ikkinchi marta saqlanmaydi.",
    )

    class Meta:
        db_table = "site_work_photos"
        app_label = "core"
        ordering = ["position", "id"]
        verbose_name = "Ish rasmi"
        verbose_name_plural = "Ish rasmlari"
        indexes = [models.Index(fields=["work", "position"], name="site_work_photo_order_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["telegram_file_unique_id"],
                condition=models.Q(telegram_file_unique_id__isnull=False),
                name="uniq_site_photo_telegram_file",
            ),
            models.UniqueConstraint(fields=["work"], condition=models.Q(is_cover=True), name="one_cover_per_work"),
        ]

    def __str__(self):
        return f"Rasm #{self.pk} — ish #{self.work_id}"

    def _scaled_width(self, side):
        return round(self.width * min(1, side / max(self.width, self.height, 1)))

    @property
    def medium_width(self):
        """Width of image_medium (the srcset "w" descriptor), from the stored size of image_large."""
        return self._scaled_width(900)

    @property
    def small_width(self):
        return self._scaled_width(480)

    def file_names(self):
        return [field.name for field in (self.image_large, self.image_medium, self.image_small) if field.name]
