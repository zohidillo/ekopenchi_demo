from django import forms

import src.core.models as models
from src.apps.core.forms.base import UzbekErrorsMixin
from src.apps.core.forms.site import CHECKBOX, INPUT, TEXTAREA

NUMBER = {"class": INPUT, "inputmode": "decimal"}
ENABLE_BLOCKED = "Kalkulyatorni yoqib bo'lmaydi — avval quyidagilarni to'ldiring:"


def keep_model_messages(form, names):
    """The model validators' own Uzbek texts: otherwise the form's general text for the same code ("min_value",
    "max_value") replaces them when the model's error reaches the form."""
    for name in names:
        for validator in form._meta.model._meta.get_field(name).validators:
            if isinstance(getattr(validator, "message", None), str):
                form.fields[name].error_messages[validator.code] = validator.message


class CalcSettingsForm(UzbekErrorsMixin, forms.ModelForm):
    """"Sayt -> Kalkulyator -> Sozlamalar": the calc_* fields of SiteSettings. Switching the calculator on is
    refused while the "Tayyorlik" checklist (pricing.readiness, passed in by the view) has a problem."""

    GROUPS = (
        ("Narx", ("calc_markup_percent", "calc_round_to", "calc_note", "calc_phone")),
        ("O'lchamlar (mm)", ("calc_min_side_mm", "calc_max_width_mm", "calc_max_height_mm", "calc_min_leaf_mm",
                             "calc_glass_inset_mm")),
        ("Holati", ("calc_enabled",)),
    )

    class Meta:
        model = models.SiteSettings
        fields = ("calc_enabled", "calc_markup_percent", "calc_round_to", "calc_note", "calc_phone", "calc_min_side_mm",
                  "calc_max_width_mm", "calc_max_height_mm", "calc_min_leaf_mm", "calc_glass_inset_mm")
        widgets = {
            "calc_enabled": forms.CheckboxInput(attrs={"class": "toggle toggle-primary"}),
            "calc_markup_percent": forms.NumberInput(attrs={**NUMBER, "step": "0.01", "min": "0", "max": "300"}),
            "calc_round_to": forms.NumberInput(attrs={**NUMBER, "step": "1", "min": "1"}),
            "calc_note": forms.Textarea(attrs={"class": TEXTAREA, "rows": 3}),
            "calc_phone": forms.TextInput(attrs={"class": INPUT, "inputmode": "tel", "placeholder": "+998 90 123 45 67"}),
            "calc_min_side_mm": forms.NumberInput(attrs={**NUMBER, "step": "10", "min": "100"}),
            "calc_max_width_mm": forms.NumberInput(attrs={**NUMBER, "step": "10", "max": "6000"}),
            "calc_max_height_mm": forms.NumberInput(attrs={**NUMBER, "step": "10", "max": "6000"}),
            "calc_min_leaf_mm": forms.NumberInput(attrs={**NUMBER, "step": "10", "min": "100"}),
            "calc_glass_inset_mm": forms.NumberInput(attrs={**NUMBER, "step": "1", "max": "200"}),
        }

    def __init__(self, *args, readiness=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.readiness = readiness
        self.fields["calc_note"].error_messages["required"] = "Narx ostidagi izohni kiriting."
        keep_model_messages(self, [name for name in self.fields if name != "calc_enabled"])

    def groups(self):
        return [(title, [self[name] for name in names]) for title, names in self.GROUPS]

    def clean_calc_enabled(self):
        enabled = self.cleaned_data.get("calc_enabled")
        missing = [text for ok, _title, problems in self.readiness if not ok for text, _url in problems]
        if enabled and missing:
            raise forms.ValidationError([ENABLE_BLOCKED] + missing)
        return enabled


class ProductChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, product):
        return product.name or f"#{product.pk}"


class CalcComponentForm(UzbekErrorsMixin, forms.ModelForm):
    """One material line. The product is picked with the CRM product combobox (Ekopen.combo); only the input of
    the chosen price source is kept (the other one is emptied), the model's clean() gives the field errors."""

    kinds = forms.TypedMultipleChoiceField(
        choices=models.KIND_CHOICES, widget=forms.CheckboxSelectMultiple, label="Qaysi turlarga",
        help_text=models.CalcComponent._meta.get_field("kinds").help_text,
        error_messages={"required": models.KINDS_EMPTY_ERROR})
    product = ProductChoiceField(
        queryset=models.Product.objects.all(), required=False, widget=forms.HiddenInput,
        label="CRM mahsuloti", help_text=models.CalcComponent._meta.get_field("product").help_text,
        error_messages={"invalid_choice": "Mahsulot topilmadi: ro'yxatdan qaytadan tanlang."})

    class Meta:
        model = models.CalcComponent
        fields = ("name", "group", "kinds", "quantity_key", "factor", "waste_percent", "price_source", "product",
                  "manual_price", "unit_length_m", "is_active", "position")
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT, "maxlength": "100"}),
            "group": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "quantity_key": forms.Select(attrs={"class": "select select-bordered w-full", "data-quantity-key": ""}),
            "factor": forms.NumberInput(attrs={**NUMBER, "step": "0.001", "min": "0.001"}),
            "waste_percent": forms.NumberInput(attrs={**NUMBER, "step": "0.01", "min": "0", "max": "100"}),
            "price_source": forms.RadioSelect,
            "manual_price": forms.NumberInput(attrs={**NUMBER, "step": "0.01", "min": "0"}),
            "unit_length_m": forms.NumberInput(attrs={**NUMBER, "step": "0.01", "min": "0.01", "placeholder": "6"}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECKBOX}),
            "position": forms.NumberInput(attrs={"class": INPUT, "min": "0", "inputmode": "numeric"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].error_messages["required"] = "Material nomini kiriting (masalan: Rom profili)."
        self.fields["quantity_key"].error_messages["required"] = "Miqdor qanday hisoblanishini tanlang."
        keep_model_messages(self, ("factor", "waste_percent", "manual_price", "unit_length_m"))

    def quantity_options(self):
        """(label, explanation) of every quantity key: the help under the select."""
        return [(label, models.QUANTITY_HELP[key]) for key, label in models.CalcQuantity.choices]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("price_source") == models.CalcComponent.PriceSource.PRODUCT:
            cleaned["manual_price"] = None
        elif cleaned.get("price_source") == models.CalcComponent.PriceSource.MANUAL:
            cleaned["product"] = None
        return cleaned


class CalcTemplateForm(UzbekErrorsMixin, forms.ModelForm):
    """A ready model: the drawing is made in the embedded constructor (calc.js "editor" mode), which writes the
    construction JSON into the hidden "structure" input; CalcTemplate.clean() checks it with schema.py."""

    class Meta:
        model = models.CalcTemplate
        fields = ("name", "kind", "position", "is_active", "structure")
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT, "maxlength": "80"}),
            "kind": forms.Select(attrs={"class": "select select-bordered w-full", "data-calc-kind": ""}),
            "position": forms.NumberInput(attrs={"class": INPUT, "min": "0", "inputmode": "numeric"}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECKBOX}),
            "structure": forms.HiddenInput(attrs={"data-calc-output": ""}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].error_messages["required"] = "Model nomini kiriting (masalan: Deraza 2 tabaqali)."
        self.fields["structure"].error_messages.update(
            required="Chizma bo'sh: konstruktorda modelni chizing.",
            invalid="Chizma o'qilmadi: sahifani yangilab, qaytadan chizing.")
