from django import forms

import src.core.models as models
from src.apps.core.forms.base import UzbekErrorsMixin
from src.services.site_images import SiteImageError, process_upload

INPUT = "input input-bordered w-full"
TEXTAREA = "textarea textarea-bordered w-full"
CHECKBOX = "checkbox checkbox-sm"
MAX_PHOTOS_PER_SAVE = 10
PHOTOS_REQUIRED = "Kamida bitta rasm yuklang: rasmsiz ish saytda ko'rinmaydi."
TOO_MANY_PHOTOS = f"Bir martada ko'pi bilan {MAX_PHOTOS_PER_SAVE} ta rasm yuklang."


class SiteSettingsForm(UzbekErrorsMixin, forms.ModelForm):
    """"Sayt -> Sayt sozlamalari": every SiteSettings field, shown in the groups of GROUPS."""

    GROUPS = (
        ("Kompaniya", ("company_name", "tagline", "about", "services_text")),
        ("Aloqa", ("phone_1", "phone_2", "phone_3", "telegram_username", "instagram_url", "address", "map_url",
                   "working_hours")),
        ("Ishlar", ("show_work_prices",)),
        ("SEO", ("seo_title", "seo_description")),
        ("Sayt holati", ("is_site_enabled",)),
        ("Bosh sahifa", ("hero_title", "hero_work", "years_experience", "projects_count", "warranty_years",
                         "free_measure", "faq_text")),
    )

    class Meta:
        model = models.SiteSettings
        fields = ("company_name", "tagline", "about", "services_text", "hero_title", "hero_work", "years_experience",
                  "projects_count", "warranty_years", "free_measure", "faq_text", "phone_1", "phone_2", "phone_3",
                  "telegram_username", "instagram_url", "address", "map_url", "working_hours", "show_work_prices",
                  "seo_title", "seo_description", "is_site_enabled")
        widgets = {
            "company_name": forms.TextInput(attrs={"class": INPUT}),
            "tagline": forms.TextInput(attrs={"class": INPUT}),
            "about": forms.Textarea(attrs={"class": TEXTAREA, "rows": 4}),
            "services_text": forms.Textarea(attrs={"class": TEXTAREA, "rows": 5}),
            "hero_title": forms.TextInput(attrs={"class": INPUT, "maxlength": "90",
                                                 "placeholder": "Issiq va jim uy — Andijonda"}),
            "hero_work": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "years_experience": forms.NumberInput(attrs={"class": INPUT, "min": "1", "max": "60", "inputmode": "numeric"}),
            "projects_count": forms.NumberInput(attrs={"class": INPUT, "min": "0", "inputmode": "numeric"}),
            "warranty_years": forms.NumberInput(attrs={"class": INPUT, "min": "1", "max": "30", "inputmode": "numeric"}),
            "free_measure": forms.CheckboxInput(attrs={"class": CHECKBOX}),
            "faq_text": forms.Textarea(attrs={"class": TEXTAREA, "rows": 6,
                                              "placeholder": "O'lchov pullikmi? | Yo'q, Andijon shahri bo'ylab bepul."}),
            "phone_1": forms.TextInput(attrs={"class": INPUT, "inputmode": "tel", "placeholder": "+998 90 123 45 67"}),
            "phone_2": forms.TextInput(attrs={"class": INPUT, "inputmode": "tel", "placeholder": "+998 90 123 45 67"}),
            "phone_3": forms.TextInput(attrs={"class": INPUT, "inputmode": "tel", "placeholder": "+998 90 123 45 67"}),
            "telegram_username": forms.TextInput(attrs={"class": INPUT, "placeholder": "ekopenchi_usta"}),
            "instagram_url": forms.URLInput(attrs={"class": INPUT, "placeholder": "https://instagram.com/..."}),
            "address": forms.TextInput(attrs={"class": INPUT}),
            "map_url": forms.URLInput(attrs={"class": INPUT, "placeholder": "https://yandex.uz/maps/..."}),
            "working_hours": forms.TextInput(attrs={"class": INPUT, "placeholder": "Har kuni 8:00–20:00"}),
            "show_work_prices": forms.CheckboxInput(attrs={"class": CHECKBOX}),
            "seo_title": forms.TextInput(attrs={"class": INPUT}),
            "seo_description": forms.TextInput(attrs={"class": INPUT}),
            "is_site_enabled": forms.CheckboxInput(attrs={"class": CHECKBOX}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["phone_1"].error_messages["required"] = "Asosiy telefon majburiy: \"Qo'ng'iroq qilish\" tugmasi shu raqamga."
        self.fields["company_name"].error_messages["required"] = "Kompaniya nomini kiriting."
        # only a published work can be the hero picture (a hidden one would leak to the site)
        hero = self.fields["hero_work"]
        hero.queryset = models.SiteWork.objects.filter(is_published=True).order_by("-published_at", "-id")
        hero.empty_label = "— eng so'nggi ish —"
        hero.error_messages["invalid_choice"] = "Bu ish topilmadi yoki saytda yashirin: ro'yxatdan qaytadan tanlang."
        for name in ("years_experience", "projects_count", "warranty_years"):
            for validator in self._meta.model._meta.get_field(name).validators:
                if isinstance(getattr(validator, "message", None), str):
                    self.fields[name].error_messages[validator.code] = validator.message

    def groups(self):
        return [(title, [self[name] for name in names]) for title, names in self.GROUPS]


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """A list of uploads (possibly empty); SiteWorkForm.clean_photos() decodes and checks each one."""

    widget = MultipleFileInput

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data] if data else []
        return [super(MultipleFileField, self).clean(item, initial) for item in files]


class SiteWorkForm(UzbekErrorsMixin, forms.ModelForm):
    """Add / edit a work in the CRM. The photos are decoded in clean_photos(), so each bad file gets its own error
    (and nothing is saved) before the work is touched; the view stores them with add_processed_photo()."""

    photos = MultipleFileField(
        required=False,
        label="Rasmlar",
        help_text=f"JPG, PNG yoki WebP; bir nechta tanlash mumkin (ko'pi bilan {MAX_PHOTOS_PER_SAVE} ta). "
                  "Birinchi rasm muqova bo'ladi.",
        widget=MultipleFileInput(attrs={
            "accept": "image/jpeg,image/png,image/webp",
            "class": "block w-full text-sm file:mr-3 file:min-h-9 file:cursor-pointer file:rounded-field "
                     "file:border-0 file:bg-base-200 file:px-3 file:font-medium file:text-base-content",
        }),
    )

    class Meta:
        model = models.SiteWork
        fields = ("title", "category", "description", "price", "is_published", "published_at")
        widgets = {
            "title": forms.TextInput(attrs={"class": INPUT, "maxlength": "120"}),
            "category": forms.Select(attrs={"class": "select select-bordered w-full"}),
            "description": forms.Textarea(attrs={"class": TEXTAREA, "rows": 4}),
            "price": forms.NumberInput(attrs={"class": INPUT, "step": "1", "min": "1", "inputmode": "numeric"}),
            "is_published": forms.CheckboxInput(attrs={"class": CHECKBOX}),
            "published_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M", attrs={"class": INPUT, "type": "datetime-local"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["published_at"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"]
        self.fields["title"].error_messages["required"] = "Sarlavhani kiriting (masalan: Oq deraza, 3 tavaqa)."
        # the model's own text (the form's general "min_value" text would replace it)
        self.fields["price"].error_messages["min_value"] = models.PRICE_ERROR
        self.processed_photos = []

    def clean_photos(self):
        files = self.cleaned_data.get("photos") or []
        if not files and self.instance.pk is None:
            raise forms.ValidationError(PHOTOS_REQUIRED)
        if len(files) > MAX_PHOTOS_PER_SAVE:
            raise forms.ValidationError(TOO_MANY_PHOTOS)
        errors, processed = [], []
        for upload in files:
            try:
                processed.append(process_upload(upload))
            except SiteImageError as error:
                errors.append(f"{upload.name}: {error}")
        if errors:
            raise forms.ValidationError(errors)
        self.processed_photos = processed
        return files


class SiteWorkFilterForm(forms.Form):
    """The filters above "Sayt -> Ishlar" (GET): category, published / hidden and a title search."""

    STATUS_CHOICES = (("", "Hammasi"), ("published", "Saytda"), ("hidden", "Yashirin"))

    q = forms.CharField(required=False, max_length=100, widget=forms.TextInput(
        attrs={"class": "grow", "placeholder": "Sarlavha", "type": "search", "data-search": "", "aria-label": "Sarlavha"}))
    category = forms.ChoiceField(
        required=False, choices=(("", "Barcha turlar"),) + tuple(models.SiteWork.Category.choices),
        widget=forms.Select(attrs={"class": "select select-bordered w-full"}))
    status = forms.ChoiceField(required=False, choices=STATUS_CHOICES,
                               widget=forms.Select(attrs={"class": "select select-bordered w-full"}))


class SiteLeadFilterForm(forms.Form):
    """The filters above "Sayt -> Arizalar" (GET): status (the tabs), source, a date range and a phone or name
    search."""

    q = forms.CharField(required=False, max_length=100, widget=forms.TextInput(
        attrs={"class": "grow", "placeholder": "Telefon yoki ism", "type": "search", "data-search": "",
               "aria-label": "Telefon yoki ism"}))
    status = forms.ChoiceField(required=False, choices=(("", "Hammasi"),) + tuple(models.SiteLead.Status.choices),
                               widget=forms.HiddenInput)
    source = forms.ChoiceField(
        required=False, choices=(("", "Barcha manbalar"),) + tuple(models.SiteLead.Source.choices),
        widget=forms.Select(attrs={"class": "select select-bordered w-full", "aria-label": "Manba"}))
    date_from = forms.DateField(required=False, widget=forms.DateInput(
        attrs={"type": "date", "class": INPUT, "aria-label": "Sanadan"}, format="%Y-%m-%d"))
    date_to = forms.DateField(required=False, widget=forms.DateInput(
        attrs={"type": "date", "class": INPUT, "aria-label": "Sanagacha"}, format="%Y-%m-%d"))


class SiteLeadNoteForm(forms.ModelForm):
    class Meta:
        model = models.SiteLead
        fields = ("admin_note",)
        widgets = {"admin_note": forms.Textarea(attrs={"class": TEXTAREA, "rows": 3, "maxlength": "2000"})}
