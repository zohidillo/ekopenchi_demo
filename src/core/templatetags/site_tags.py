from django import template

from src.services.calculator import schema
from src.services.daily_summary import format_sum

register = template.Library()


@register.filter
def uz_phone(value):
    """"+998901234567" -> "+998 90 123 45 67" (stored numbers are normalised by SiteSettings)."""
    value = value or ""
    if len(value) != 13 or not value.startswith("+998"):
        return value
    return f"{value[:4]} {value[4:6]} {value[6:9]} {value[9:11]} {value[11:]}"


@register.filter
def money(value):
    """1500000 -> "1 500 000" (the template adds "so'm")."""
    return format_sum(value)


@register.filter
def cm(value):
    """Millimetres -> centimetres as the calculator shows them: 3500 -> "350", 905 -> "90.5"."""
    return schema.cm(int(value or 0))
