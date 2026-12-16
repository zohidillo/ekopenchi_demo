from django.conf import settings

from src.services import site_leads
from src.services.telegram_bot.linking import pending_count


def telegram_requests(request):
    """tg_pending_requests: the sidebar badge of "Telegram so'rovlar" (one count query, cached for 30 s)."""
    if getattr(request, "is_public_site", False):
        return {}  # the public site has no sidebar (and must not touch the session)
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"tg_pending_requests": pending_count()}


def public_site(request):
    """public_site_url: the "Sayt -> Saytni ochish" link of the CRM sidebar (a setting, no query)."""
    return {"public_site_url": settings.PUBLIC_SITE_URL}


def site_leads_badge(request):
    """site_leads_new: the "Sayt -> Arizalar" badge (new leads; one count query, cached for 30 s and cleared by
    create_lead / set_status). Superusers only: the section is theirs."""
    if getattr(request, "is_public_site", False):
        return {}  # the public site has no sidebar (and must not touch the session)
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_superuser:
        return {}
    return {"site_leads_new": site_leads.new_count()}
