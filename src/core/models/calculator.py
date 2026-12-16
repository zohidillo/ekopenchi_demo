from decimal import Decimal

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

import src.core.models.base as core_models
from src.core.models.products import Product
from src.core.models.site import SiteSettings
from src.services.calculator import schema

KIND_CHOICES = tuple(schema.KINDS.items())

KINDS_EMPTY_ERROR = "Kamida bitta turni tanlang (deraza, eshik yoki balkon bloki)."
PRODUCT_REQUIRED_ERROR = "Narx CRM mahsulotidan olinsa, mahsulotni tanlang."
MANUAL_PRICE_REQUIRED_ERROR = "Qo'lda narx tanlangan: 0 dan katta narx kiriting."
UNIT_LENGTH_ERROR = "Dona uzunligi faqat metrda o'lchanadigan miqdorlarga (nomi \"m\" bilan tugaydi) qo'yiladi."
UNIT_LENGTH_POSITIVE_ERROR = "Dona uzunligi 0 dan katta bo'lsin (masalan 6)."
FACTOR_ERROR = "Koeffitsiyent 0 dan katta bo'lsin (masalan 1 yoki 2)."
WASTE_ERROR = "Chiqindi foizi 0–100 oralig'ida bo'lsin."
TEMPLATE_KIND_ERROR = "Model turi chizmadagi tur bilan bir xil bo'lsin."
TEMPLATE_STRUCTURE_ERROR = "Chizmada xato: {message}"


class CalcQuantity(models.TextChoices):
    """What a material line is counted in: the keys of src/services/calculator/geometry.py (one item; the
    visitor's "Soni" multiplies them later). Keys ending in "_m" are lengths in metres."""

    FRAME_LENGTH_M = "frame_length_m", "Rom uzunligi, m"
    IMPOST_LENGTH_M = "impost_length_m", "Impost uzunligi, m"
    WINDOW_SASH_LENGTH_M = "window_sash_length_m", "Deraza tabaqasi profili, m"
    DOOR_SASH_LENGTH_M = "door_sash_length_m", "Eshik tabaqasi profili, m"
    PROFILE_TOTAL_LENGTH_M = "profile_total_length_m", "Jami profil uzunligi, m"
    GLASS_AREA_M2 = "glass_area_m2", "Oyna yuzasi, m²"
    PANEL_AREA_M2 = "panel_area_m2", "Panel yuzasi, m²"
    SEAL_LENGTH_M = "seal_length_m", "Rezina uzunligi, m"
    BEAD_LENGTH_M = "bead_length_m", "Shtapik uzunligi, m"
    TURN_SASH_COUNT = "turn_sash_count", "Ochiladigan deraza tabaqalari, dona"
    TILT_SASH_COUNT = "tilt_sash_count", "Fortochkalar, dona"
    DOOR_LEAF_COUNT = "door_leaf_count", "Eshik tabaqalari, dona"
    ITEM_COUNT = "item_count", "Buyum, dona"
    AREA_M2 = "area_m2", "Buyum yuzasi, m²"

    @classmethod
    def is_length(cls, key):
        return bool(key) and key.endswith("_m")


QUANTITY_HELP = {
    "frame_length_m": "Rom perimetri: 2 × (eni + bo'yi), metr.",
    "impost_length_m": "Bo'laklarni ajratuvchi impostlar uzunligi, metr.",
    "window_sash_length_m": "Ochiladigan deraza tabaqalari perimetri (ochilmaydiganlar kirmaydi), metr.",
    "door_sash_length_m": "Eshik tabaqalari perimetri, metr.",
    "profile_total_length_m": "Rom + impost + deraza va eshik tabaqalari uzunligi (armatura uchun), metr.",
    "glass_area_m2": "Oynalar yuzasi, har tomondan profil eni ayirilgan, kvadrat metr.",
    "panel_area_m2": "Sendvich panellar yuzasi (\"Pasti panel\"ning pastki qismi ham), kvadrat metr.",
    "seal_length_m": "Rom + deraza va eshik tabaqalari perimetri, metr.",
    "bead_length_m": "Har bir oyna yoki panel atrofi (shtapik), metr.",
    "turn_sash_count": "Ochiladigan va ochilib-qiyalaydigan deraza tabaqalari soni.",
    "tilt_sash_count": "Fortochkalar (tepadan qiyalaydigan) soni.",
    "door_leaf_count": "Eshik tabaqalari soni.",
    "item_count": "Har bir buyum uchun 1 (masalan, bitta montaj to'plami).",
    "area_m2": "Buyum yuzasi: eni × bo'yi, kvadrat metr.",
}


class CalcComponent(core_models.BaseModel):
    """One material line of the calculator: how much of it a construction needs (quantity_key × factor + waste)
    and where its price comes from (a CRM product's warehouse sale price or a manual price). Profiles sold by the
    6 m bar set unit_length_m; src/services/calculator/pricing.py adds the lines of one product together before
    rounding up to whole bars. Only active lines count; an active line without a price stops the estimate."""

    class Group(models.TextChoices):
        PROFILE = "profile", "Profil"
        GLASS = "glass", "Oyna va panel"
        FITTINGS = "fittings", "Furnitura"
        OTHER = "other", "Boshqa"

    class PriceSource(models.TextChoices):
        PRODUCT = "product", "CRM mahsuloti"
        MANUAL = "manual", "Qo'lda narx"

    name = models.CharField(
        max_length=100,
        verbose_name="Nomi",
        help_text="Material nomi, faqat admin ko'radi (masalan: Rom profili, Oyna (steklopaket), Rezina).",
    )
    group = models.CharField(
        max_length=10,
        choices=Group.choices,
        default=Group.OTHER,
        verbose_name="Guruh",
        help_text="Faqat ro'yxatda guruhlab ko'rsatish uchun: Profil, Oyna va panel, Furnitura yoki Boshqa.",
    )
    kinds = ArrayField(
        models.CharField(max_length=10, choices=KIND_CHOICES),
        error_messages={"blank": KINDS_EMPTY_ERROR, "null": KINDS_EMPTY_ERROR},
        verbose_name="Qaysi turlarga",
        help_text="Bu material qaysi buyumlarda ishlatiladi: deraza, eshik, balkon bloki (kamida bittasi).",
    )
    quantity_key = models.CharField(
        max_length=30,
        choices=CalcQuantity.choices,
        verbose_name="Miqdor",
        help_text="Material miqdori chizmadan qanday hisoblanadi.\n"
                  + "\n".join(f"{label}: {QUANTITY_HELP[key]}" for key, label in CalcQuantity.choices),
    )
    factor = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        default=Decimal("1"),
        validators=[MinValueValidator(Decimal("0.001"), message=FACTOR_ERROR)],
        verbose_name="Koeffitsiyent",
        help_text="Miqdor shunga ko'paytiriladi. Masalan, rezina rom va tabaqaga ikki qator qo'yilsa — 2.",
    )
    waste_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0"),
        validators=[MinValueValidator(0, message=WASTE_ERROR), MaxValueValidator(100, message=WASTE_ERROR)],
        verbose_name="Chiqindi, %",
        help_text="Bar bilan sotiladigan profillarda odatda 0 qo'ying — donaga yaxlitlash zaxirani o'zi beradi.",
    )
    price_source = models.CharField(
        max_length=10,
        choices=PriceSource.choices,
        default=PriceSource.MANUAL,
        verbose_name="Narx manbai",
        help_text="CRM mahsuloti: narx ombordagi sotish narxidan olinadi. Qo'lda narx: pastdagi narx ishlatiladi.",
    )
    product = models.ForeignKey(
        Product,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="calc_components",
        verbose_name="CRM mahsuloti",
        help_text="Narx manbai \"CRM mahsuloti\" bo'lsa: narx shu mahsulotning ombordagi sotish narxidan olinadi.",
    )
    manual_price = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"), message=MANUAL_PRICE_REQUIRED_ERROR)],
        verbose_name="Qo'lda narx, so'm",
        help_text="Bir birlik narxi (metr, m², dona yoki bitta bar). Narx manbai \"Qo'lda narx\" bo'lsa ishlatiladi.",
    )
    unit_length_m = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"), message=UNIT_LENGTH_POSITIVE_ERROR)],
        verbose_name="Dona uzunligi, m",
        help_text="Mahsulot dona bilan sotilsa, bir donaning uzunligi (masalan 6). Bo'sh bo'lsa, narx miqdorning "
                  "o'z birligiga (m, m², dona) olinadi.",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Faol",
        help_text="O'chiq material narxga qo'shilmaydi. Narxi kiritilgach yoqing.",
    )
    position = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Tartib",
        help_text="Guruh ichida shu tartibda turadi (kichigi birinchi).",
    )

    class Meta:
        db_table = "calc_components"
        app_label = "core"
        ordering = ["group", "position", "id"]
        verbose_name = "Kalkulyator materiali"
        verbose_name_plural = "Kalkulyator materiallari"
        indexes = [models.Index(fields=["is_active", "group", "position"], name="calc_component_active_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(is_active=False)
                | models.Q(price_source="product", product__isnull=False)
                | models.Q(price_source="manual", manual_price__isnull=False, manual_price__gt=0),
                name="calc_component_active_has_price",
                violation_error_message="Faol materialning narxi bo'lsin: CRM mahsulotini tanlang yoki qo'lda narx kiriting.",
            ),
            models.CheckConstraint(
                condition=models.Q(unit_length_m__isnull=True) | models.Q(unit_length_m__gt=0),
                name="calc_component_unit_length_gt_0",
                violation_error_message=UNIT_LENGTH_POSITIVE_ERROR,
            ),
            models.CheckConstraint(condition=models.Q(factor__gt=0), name="calc_component_factor_gt_0",
                                   violation_error_message=FACTOR_ERROR),
            models.CheckConstraint(condition=models.Q(waste_percent__gte=0, waste_percent__lte=100),
                                   name="calc_component_waste_0_100", violation_error_message=WASTE_ERROR),
            models.CheckConstraint(condition=~models.Q(kinds=[]), name="calc_component_kinds_not_empty",
                                   violation_error_message=KINDS_EMPTY_ERROR),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        errors = {}
        if self.unit_length_m is not None and not CalcQuantity.is_length(self.quantity_key):
            errors["unit_length_m"] = UNIT_LENGTH_ERROR
        if self.is_active and self.price_source == self.PriceSource.PRODUCT and self.product_id is None:
            errors["product"] = PRODUCT_REQUIRED_ERROR
        if self.is_active and self.price_source == self.PriceSource.MANUAL and not (self.manual_price or 0) > 0:
            errors["manual_price"] = MANUAL_PRICE_REQUIRED_ERROR
        if errors:
            raise ValidationError(errors)

    @property
    def kind_labels(self):
        return [schema.KINDS.get(kind, kind) for kind in self.kinds or []]

    @property
    def quantity_help(self):
        return QUANTITY_HELP.get(self.quantity_key, "")


class CalcTemplate(core_models.BaseModel):
    """A ready model shown at the top of the calculator page (/kalkulyator/): a full construction in the format of
    src/services/calculator/schema.py. The visitor starts from it and edits it."""

    name = models.CharField(
        max_length=80,
        verbose_name="Nomi",
        help_text="Kartochkada chizma ostida ko'rinadi (masalan: Deraza 2 tabaqali).",
    )
    kind = models.CharField(
        max_length=10,
        choices=KIND_CHOICES,
        verbose_name="Turi",
        help_text="Qaysi bo'limda chiqadi: Deraza, Eshik yoki Balkon bloki.",
    )
    structure = models.JSONField(
        verbose_name="Chizma",
        help_text="Model tuzilishi (o'lchamlar millimetrda). Konstruktorda chizib saqlanadi.",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Saytda ko'rinadi",
        help_text="O'chirilsa, model saytdagi ro'yxatda chiqmaydi.",
    )
    position = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Tartib",
        help_text="Bir tur ichida shu tartibda turadi (kichigi birinchi).",
    )

    class Meta:
        db_table = "calc_templates"
        app_label = "core"
        ordering = ["kind", "position", "id"]
        verbose_name = "Kalkulyator modeli"
        verbose_name_plural = "Kalkulyator modellari"
        indexes = [models.Index(fields=["is_active", "kind", "position"], name="calc_template_active_idx")]
        constraints = [
            models.UniqueConstraint(fields=["kind", "name"], name="uniq_calc_template_kind_name",
                                    violation_error_message="Shu turda bu nomli model bor: boshqa nom bering."),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        try:
            construction = schema.validate(self.structure, SiteSettings.get_solo())
        except schema.ConstructionError as error:
            raise ValidationError({"structure": TEMPLATE_STRUCTURE_ERROR.format(message=error.message)})
        if self.kind and construction.kind != self.kind:
            raise ValidationError({"structure": TEMPLATE_KIND_ERROR})
