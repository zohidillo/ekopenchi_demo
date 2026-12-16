"""CRM "Sayt" section (superusers only; a seller gets 403): the public site's settings and its works.
The usta posts works through the bot (src/services/site_works.py); here the admin edits, hides, adds photos,
sets the cover, orders the photos and deletes."""
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, ListView, UpdateView

import src.core.models as models
from src.apps.core.forms.base import FORM_ERROR_SUMMARY
# by name: src/apps/core/__init__.py star-imports leave src.apps.core.forms pointing at django.forms
from src.apps.core.forms.site import SiteSettingsForm, SiteWorkFilterForm, SiteWorkForm
from src.services.site_images import add_processed_photo, delete_photo, move_photo, set_cover

WORKS_URL = "/site/works/"
SETTINGS_URL = "/site/settings/"


def superuser_required(view):
    """The check of the settings views (request.user.is_superuser); here it answers 403."""
    def wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied("Bu sahifa faqat administrator uchun.")
        return view(request, *args, **kwargs)

    return wrapped


class SuperuserRequiredMixin:
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied("Bu sahifa faqat administrator uchun.")
        return super().dispatch(request, *args, **kwargs)


@superuser_required
def site_settings_view(request):
    site = models.SiteSettings.get_solo(request)
    if request.method == "POST":
        form = SiteSettingsForm(request.POST, instance=site)
        if form.is_valid():
            row = form.save(commit=False)
            row.modified_by = request.user
            row.save()
            messages.success(request, "Sayt sozlamalari saqlandi")
            return redirect(SETTINGS_URL)
        messages.error(request, FORM_ERROR_SUMMARY)
    else:
        form = SiteSettingsForm(instance=site)
    return render(request, "pages/site/settings.html", {
        "form": form, "site": site, "public_site_url": settings.PUBLIC_SITE_URL})


def admin_works():
    covers = models.SiteWorkPhoto.objects.filter(is_cover=True).only("id", "work_id", "image_small", "width", "height")
    return models.SiteWork.objects.annotate(photo_count=Count("photos")).prefetch_related(
        Prefetch("photos", queryset=covers, to_attr="cover_photos"))


class SiteWorkListView(SuperuserRequiredMixin, ListView):
    template_name = "pages/site/works_list.html"
    context_object_name = "works"
    paginate_by = 20

    def get_queryset(self):
        self.filter_form = SiteWorkFilterForm(self.request.GET or None)
        queryset = admin_works()
        if self.filter_form.is_valid():
            data = self.filter_form.cleaned_data
            if data["q"]:
                queryset = queryset.filter(Q(title__icontains=data["q"]) | Q(description__icontains=data["q"]))
            if data["category"]:
                queryset = queryset.filter(category=data["category"])
            if data["status"]:
                queryset = queryset.filter(is_published=data["status"] == "published")
        return queryset.order_by("-published_at", "-id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        site = models.SiteSettings.get_solo(self.request)
        for work in context["works"]:
            work.attach_site(site)
        context.update(filter_form=self.filter_form, site=site, public_site_url=settings.PUBLIC_SITE_URL)
        return context


class SiteWorkFormMixin(SuperuserRequiredMixin):
    model = models.SiteWork
    form_class = SiteWorkForm
    template_name = "pages/site/work_form.html"

    def form_valid(self, form):
        with transaction.atomic():
            work = form.save(commit=False)
            if work.pk is None:
                work.created_by = self.request.user
                work.source = models.SiteWork.Source.WEB
            work.modified_by = self.request.user
            work.save()
            for processed in form.processed_photos:
                add_processed_photo(work, processed)
        self.object = work
        added = len(form.processed_photos)
        messages.success(self.request, f"Ish saqlandi: {work.title}" + (f" (+{added} ta rasm)" if added else ""))
        return redirect(f"/site/works/{work.pk}/update/")

    def form_invalid(self, form):
        messages.error(self.request, FORM_ERROR_SUMMARY)
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        work = context.get("object")
        context["photos"] = list(work.photos.order_by("position", "id")) if work is not None and work.pk else []
        context["public_site_url"] = settings.PUBLIC_SITE_URL
        return context


class SiteWorkCreateView(SiteWorkFormMixin, CreateView):
    pass


class SiteWorkUpdateView(SiteWorkFormMixin, UpdateView):
    pass


@require_POST
@superuser_required
def site_work_delete_view(request, pk):
    work = get_object_or_404(models.SiteWork, pk=pk)
    title = work.title
    work.delete()  # its photos and their files go too (src/core/signals/site.py)
    messages.success(request, f"Ish o'chirildi: {title}")
    return redirect(WORKS_URL)


@require_POST
@superuser_required
def site_work_toggle_view(request, pk):
    work = get_object_or_404(models.SiteWork, pk=pk)
    work.is_published = not work.is_published
    work.modified_by = request.user
    work.save(update_fields=["is_published", "modified_by", "updated_at"])
    state = "Saytda ko'rsatildi" if work.is_published else "Saytdan yashirildi"
    messages.success(request, f"{state}: {work.title}")
    return redirect(request.POST.get("next") if request.POST.get("next", "").startswith(WORKS_URL) else WORKS_URL)


@require_POST
@superuser_required
def site_work_photo_view(request, pk):
    """One photo of the edit page: action = cover | delete | left | right."""
    photo = get_object_or_404(models.SiteWorkPhoto, pk=pk)
    action = request.POST.get("action")
    if action == "cover":
        set_cover(photo)
        messages.success(request, "Muqova o'zgardi")
    elif action == "delete":
        delete_photo(photo)
        messages.success(request, "Rasm o'chirildi")
    elif action in ("left", "right"):
        move_photo(photo, -1 if action == "left" else 1)
    else:
        messages.error(request, "Noma'lum amal.")
    return redirect(f"/site/works/{photo.work_id}/update/#rasmlar")
