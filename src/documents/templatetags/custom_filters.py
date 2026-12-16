from django import template

register = template.Library()


@register.filter
def format_date(value):
    return value.strftime('%d.%m.%Y %H:%M')


@register.filter
def get_value(obj, key):
    return obj[key]


@register.filter
def time_ago_uz(value):
    """"hozirgina", "5 daqiqa oldin", "3 soat oldin", "kecha 14:05", else "18.10.2026 14:05" (local time)."""
    from django.utils import timezone

    if not value:
        return ""
    local = timezone.localtime(value)
    seconds = (timezone.now() - value).total_seconds()
    if seconds < 60:
        return "hozirgina"
    if seconds < 3600:
        return f"{int(seconds // 60)} daqiqa oldin"
    today = timezone.localdate()
    if local.date() == today:
        return f"{int(seconds // 3600)} soat oldin"
    if (today - local.date()).days == 1:
        return f"kecha {local:%H:%M}"
    return f"{local:%d.%m.%Y %H:%M}"
