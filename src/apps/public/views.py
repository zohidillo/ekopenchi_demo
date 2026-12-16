"""Public site (ekopenchi.uz): read-only pages for visitors. Only published works with at least one photo are shown;
anything else is 404. Every visible text lives in templates/public/ (a Russian version later only adds templates or
translations, no Python strings to hunt down). Query budget, asserted in test_public_pages.py: the settings row once
per request, then one query for the works and one for their cover photos."""
import json
import re

from django.conf import settings
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db.models import Count, Exists, OuterRef, Prefetch, Window
from django.http import Http404, HttpResponsePermanentRedirect
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.generic import DetailView, ListView, TemplateView
from django.views.static import serve

import src.core.models as core_models
from src.services import site_leads

# work photos have random UUID names and are never rewritten: the browser may keep them for a year
PUBLIC_MEDIA_CACHE = "public, max-age=31536000, immutable"
HOME_WORKS = 6
RELATED_WORKS = 4
CLOSED_RETRY_AFTER = 3600
CATEGORY_PARAM = "tur"
JSON_LD_ESCAPES = {ord("<"): "\\u003C", ord(">"): "\\u003E", ord("&"): "\\u0026"}
HOURS_RE = re.compile(r"(\d{1,2})[:.](\d{2})\s*[–—-]\s*(\d{1,2})[:.](\d{2})")


def public_media(request, path):
    """PUBLIC_MEDIA_URL from PUBLIC_MEDIA_ROOT on both hosts, without a login (Caddy serves it directly on the VPS)."""
    response = serve(request, path, document_root=settings.PUBLIC_MEDIA_ROOT)
    if response.status_code == 200:
        response["Cache-Control"] = PUBLIC_MEDIA_CACHE
    return response


# ---------- data ----------

def published_works():
    """Published works that have a photo (a work without photos never reaches the site)."""
    photos = core_models.SiteWorkPhoto.objects.filter(work=OuterRef("pk"))
    return core_models.SiteWork.objects.filter(is_published=True).filter(Exists(photos))


def with_covers(queryset):
    """Each work's cover in work.cover_photos: one extra query for the whole page, whatever the number of works."""
    covers = core_models.SiteWorkPhoto.objects.filter(is_cover=True).only(
        "id", "work_id", "image_large", "image_medium", "image_small", "width", "height")
    return queryset.only("id", "title", "slug", "category", "price", "published_at").prefetch_related(
        Prefetch("photos", queryset=covers, to_attr="cover_photos"))


def attach_site(works, site):
    return [work.attach_site(site) for work in works]


def absolute(path):
    return f"{settings.PUBLIC_SITE_URL}{path}"


def json_ld(data):
    """<script type="application/ld+json"> body: valid JSON that cannot close the script tag."""
    return json.dumps(data, ensure_ascii=False).translate(JSON_LD_ESCAPES)


def opening_hours(text):
    """"Har kuni 8:00–20:00" -> "Mo-Su 08:00-20:00" (schema.org); None when the text has no plain daily range."""
    match = HOURS_RE.search(text or "")
    if not match or (re.search(r"[A-Za-z]", HOURS_RE.sub("", text)) and "har kuni" not in text.lower()):
        return None
    h1, m1, h2, m2 = match.groups()
    return f"Mo-Su {int(h1):02d}:{m1}-{int(h2):02d}:{m2}"


def business_json_ld(site, image=None):
    data = {
        "@context": "https://schema.org",
        "@type": "HomeAndConstructionBusiness",
        "name": site.company_name,
        "url": absolute("/"),
        "telephone": site.phone_1,
        "address": {"@type": "PostalAddress", "addressLocality": "Andijon", "addressRegion": "Andijon viloyati",
                    "addressCountry": "UZ"},
        "areaServed": {"@type": "AdministrativeArea", "name": "Andijon viloyati"},
    }
    if site.tagline:
        data["description"] = site.page_description
    if site.address:
        data["address"]["streetAddress"] = site.address
    same_as = [url for url in (site.instagram_url, site.telegram_url) if url]
    if same_as:
        data["sameAs"] = same_as
    hours = opening_hours(site.working_hours)
    if hours:
        data["openingHours"] = hours
    if site.map_url:
        data["hasMap"] = site.map_url
    if image is not None:
        data["image"] = absolute(image.image_large.url)
    return data


def faq_json_ld(items):
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": question,
                        "acceptedAnswer": {"@type": "Answer", "text": answer}} for question, answer in items],
    }


def hero_photo(site, works):
    """The hero picture: the chosen work (if it is still published and has a photo), else the newest work's cover,
    else None (the template draws a window). No query unless the chosen work is not among the newest ones."""
    if site.hero_work_id:
        chosen = next((work for work in works if work.pk == site.hero_work_id), None)
        if chosen is None:
            chosen = with_covers(published_works().filter(pk=site.hero_work_id)).first()
        if chosen is not None and chosen.cover is not None:
            return titled(chosen.cover, chosen)
    return titled(works[0].cover, works[0]) if works and works[0].cover else None


def titled(photo, work):
    """The photo with its work's title for the alt text (photo.work would be one more query)."""
    photo.work_title = work.title
    return photo


def work_json_ld(site, work, photos):
    return {
        "@context": "https://schema.org",
        "@type": "CreativeWork",
        "name": work.title,
        "url": absolute(work.get_absolute_url()),
        "description": work.description or work.title,
        "genre": work.get_category_display(),
        "dateCreated": work.published_at.date().isoformat(),
        "creator": {"@type": "HomeAndConstructionBusiness", "name": site.company_name, "url": absolute("/"),
                    "telephone": site.phone_1},
        "image": [{"@type": "ImageObject", "contentUrl": absolute(photo.image_large.url), "width": photo.width,
                   "height": photo.height, "caption": work.title} for photo in photos],
    }


# ---------- context, closed site ----------

def public_context(request):
    """site (SiteSettings, one query per request) and the canonical URL of this page on PUBLIC_SITE_URL."""
    return {
        "site": core_models.SiteSettings.get_solo(request),
        "base_url": settings.PUBLIC_SITE_URL,
        "canonical_url": absolute(request.path),
    }


def lead_context(site):
    """The "call me back" form's fresh signed timestamp (never cached: every render signs a new one)."""
    return {"lead_token": site_leads.lead_token()} if site.leads_enabled else {}


def closed_response(request):
    response = render(request, "public/closed.html", public_context(request), status=503)
    response["Retry-After"] = str(CLOSED_RETRY_AFTER)
    return response


class PublicPageMixin:
    """Every public page: 503 "Sayt vaqtincha yopiq" while SiteSettings.is_site_enabled is off."""

    def dispatch(self, request, *args, **kwargs):
        if not core_models.SiteSettings.get_solo(request).is_site_enabled:
            return closed_response(request)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(public_context(self.request))
        return context


def public_page(view):
    """PublicPageMixin for function views (robots.txt, sitemap.xml)."""
    def wrapped(request, *args, **kwargs):
        if not core_models.SiteSettings.get_solo(request).is_site_enabled:
            return closed_response(request)
        return view(request, *args, **kwargs)

    return wrapped


class WindowCountPaginator(Paginator):
    """The total comes from COUNT(*) OVER () inside the page query itself: one query instead of COUNT + page."""

    def page(self, number):
        try:
            number = int(number)
        except (TypeError, ValueError) as error:
            raise PageNotAnInteger("Sahifa raqami noto'g'ri") from error
        if number < 1:
            raise EmptyPage("Sahifa topilmadi")
        bottom = (number - 1) * self.per_page
        rows = list(self.object_list.annotate(total_rows=Window(Count("pk")))[bottom:bottom + self.per_page])
        if not rows and number > 1:
            raise EmptyPage("Sahifa topilmadi")
        self.__dict__["count"] = rows[0].total_rows if rows else 0
        return self._get_page(rows, number, self)


# ---------- pages ----------

@method_decorator(ensure_csrf_cookie, name="dispatch")  # the "Aloqa" form posts with the CSRF cookie, no session
class HomeView(PublicPageMixin, TemplateView):
    template_name = "public/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        site = context["site"]
        works = attach_site(with_covers(published_works())[:HOME_WORKS], site)
        cover = works[0].cover if works else None
        faq = site.faq_items()
        context.update(works=works, og_image=cover, json_ld=json_ld(business_json_ld(site, cover)),
                       categories=core_models.SiteWork.Category.choices, hero_photo=hero_photo(site, works),
                       about_photo=works[1].cover if len(works) > 1 else None, faq=faq,
                       faq_json_ld=json_ld(faq_json_ld(faq)) if faq else "", **lead_context(site))
        return context


class WorkListView(PublicPageMixin, ListView):
    template_name = "public/works.html"
    context_object_name = "works"
    paginate_by = 12
    paginator_class = WindowCountPaginator

    def category(self):
        value = self.request.GET.get(CATEGORY_PARAM, "")
        return value if value in core_models.SiteWork.Category.values else ""

    def get_queryset(self):
        queryset = published_works()
        if self.category():
            queryset = queryset.filter(category=self.category())
        return with_covers(queryset)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attach_site(context["works"], context["site"])
        category = self.category()
        page = context["page_obj"].number
        query = "&".join(part for part in (f"{CATEGORY_PARAM}={category}" if category else "",
                                           f"page={page}" if page > 1 else "") if part)
        context.update(
            category=category,
            category_label=core_models.SiteWork.Category(category).label if category else "",
            categories=core_models.SiteWork.Category.choices,
            canonical_url=absolute(self.request.path) + (f"?{query}" if query else ""),
            og_image=next((work.cover for work in context["works"] if work.cover), None),
        )
        return context


@method_decorator(ensure_csrf_cookie, name="dispatch")  # the "Shunga o'xshash ish kerak" form
class WorkDetailView(PublicPageMixin, DetailView):
    template_name = "public/work_detail.html"
    context_object_name = "work"

    def get_object(self, queryset=None):
        photos = core_models.SiteWorkPhoto.objects.order_by("position", "id")
        work = published_works().prefetch_related(Prefetch("photos", queryset=photos)).filter(
            pk=self.kwargs["pk"]).first()
        if work is None:
            raise Http404
        return work

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if kwargs["slug"] != self.object.slug:
            return HttpResponsePermanentRedirect(self.object.get_absolute_url())
        return self.render_to_response(self.get_context_data(object=self.object))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        site, work = context["site"], self.object
        work.attach_site(site)
        photos = list(work.photos.all())
        related = with_covers(published_works().filter(category=work.category).exclude(pk=work.pk))
        context.update(
            photos=photos,
            related=attach_site(related[:RELATED_WORKS], site),
            og_image=work.cover,
            canonical_url=absolute(work.get_absolute_url()),
            json_ld=json_ld(work_json_ld(site, work, photos)),
            **lead_context(site),
        )
        return context


@public_page
def robots_txt(request):
    return render(request, "public/robots.txt", {"base_url": settings.PUBLIC_SITE_URL}, content_type="text/plain")


def page_not_found(request, exception=None):
    """handler404 of config/urls_public.py: the public-styled 404 (the CRM host keeps Django's default one)."""
    return render(request, "public/404.html", public_context(request), status=404)
