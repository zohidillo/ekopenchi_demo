"""Uzbek default error messages for every project form.

LANGUAGE_CODE stays "en-us" on purpose (switching it would also translate unrelated strings and change date formats),
so the defaults Django writes in English are replaced here, field by field. A message a form or model sets itself
("Ismni kiriting.", "Haridorni tanlang.") is kept: only messages still equal to Django's own default are replaced.
"""
from django.utils.translation import gettext_lazy
from django import forms

REQUIRED = gettext_lazy("Bu maydonni to'ldiring.")
INVALID = gettext_lazy("Qiymat noto'g'ri.")
INVALID_NUMBER = gettext_lazy("Son kiriting.")
INVALID_DATE = gettext_lazy("Sanani to'g'ri kiriting.")
INVALID_CHOICE = gettext_lazy("Ro'yxatdagi qiymatlardan birini tanlang.")

# the one short toast of a form that came back with errors; the messages themselves are under the fields
FORM_ERROR_SUMMARY = gettext_lazy("Saqlab bo'lmadi: belgilangan maydonlarni tuzating.")

UZ_ERROR_MESSAGES = {
    "required": REQUIRED,
    "invalid": INVALID,
    "invalid_choice": INVALID_CHOICE,
    "max_length": gettext_lazy("Ko'pi bilan %(limit_value)d ta belgi bo'lishi kerak (hozir %(show_value)d ta)."),
    "min_length": gettext_lazy("Kamida %(limit_value)d ta belgi bo'lishi kerak (hozir %(show_value)d ta)."),
    "min_value": gettext_lazy("Qiymat %(limit_value)s dan kichik bo'lmasligi kerak."),
    "max_value": gettext_lazy("Qiymat %(limit_value)s dan katta bo'lmasligi kerak."),
    "max_digits": gettext_lazy("Ko'pi bilan %(max)s ta raqam bo'lishi mumkin."),
    "max_decimal_places": gettext_lazy("Verguldan keyin ko'pi bilan %(max)s ta raqam bo'lishi mumkin."),
    "max_whole_digits": gettext_lazy("Verguldan oldin ko'pi bilan %(max)s ta raqam bo'lishi mumkin."),
}


def uzbek_messages_for(field):
    messages = dict(UZ_ERROR_MESSAGES)
    if isinstance(field, (forms.IntegerField, forms.DecimalField, forms.FloatField)):
        messages["invalid"] = INVALID_NUMBER
    elif isinstance(field, (forms.DateField, forms.DateTimeField, forms.TimeField)):
        messages["invalid"] = INVALID_DATE
    return messages


def django_default_messages(field):
    """The English defaults Django gives this field class (merged along the class hierarchy)."""
    defaults = {}
    for cls in reversed(type(field).__mro__):
        defaults.update(getattr(cls, "default_error_messages", {}))
    return defaults


class UzbekErrorsMixin:
    """Put first in the bases: class MyForm(UzbekErrorsMixin, forms.ModelForm)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            defaults = django_default_messages(field)
            for code, message in uzbek_messages_for(field).items():
                current = field.error_messages.get(code)
                # validator codes (max_length, min_value, ...) have no entry until set: Field.run_validators
                # uses error_messages[code] when present
                if current is None or current == defaults.get(code):
                    field.error_messages[code] = message
