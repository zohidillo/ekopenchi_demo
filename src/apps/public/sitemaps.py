from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

import src.core.models as core_models
from src.apps.public.views import published_works

PUBLIC_URLCONF = "config.urls_public"


class PublicSitemap(Sitemap):
    """Absolute URLs on PUBLIC_SITE_URL, whatever host or scheme the request came with (Caddy talks plain HTTP)."""

    def get_protocol(self, protocol=None):
        return urlsplit(settings.PUBLIC_SITE_URL).scheme or "https"

    def get_domain(self, site=None):
        return urlsplit(settings.PUBLIC_SITE_URL).netloc


class PagesSitemap(PublicSitemap):
    changefreq = "weekly"
    priority = 1.0

    def items(self):
        pages = ["public-home", "public-works"]
        if core_models.SiteSettings.objects.filter(calc_enabled=True).exists():
            pages.append("public-calculator")
        return pages

    def location(self, item):
        return reverse(item, urlconf=PUBLIC_URLCONF)


class WorksSitemap(PublicSitemap):
    changefreq = "monthly"
    priority = 0.7

    def items(self):
        return published_works().only("id", "slug", "updated_at").order_by("-published_at", "-id")

    def lastmod(self, work):
        return work.updated_at


SITEMAPS = {"pages": PagesSitemap, "works": WorksSitemap}
