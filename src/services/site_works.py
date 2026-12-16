"""Works posted through the bot: one photo (or one photo of an album) -> a SiteWork with its photos.

Called by the bot runner (src/services/telegram_bot/runner.py) for handlers.SaveSitePhoto, one photo at a time.
The caption's first line is the title, the rest the description; in an album the caption may come with any photo
and fills the title while it is still the default one. An album is one work per (author, media_group_id), safe
whether its photos arrive in one getUpdates batch or several. A failed download or a bad image never leaves an
empty work behind. Personal data (chat ids) is never logged."""
import logging
from dataclasses import dataclass
from io import BytesIO
from typing import Optional

from django.db import transaction

import src.core.models as core_models
from src.services.site_images import SiteImageError, add_photo
from src.services.telegram import KIND_TOO_LARGE

logger = logging.getLogger(__name__)

DOWNLOAD_FAILED = "Rasmni Telegramdan yuklab bo'lmadi, qaytadan yuboring."
DOWNLOAD_TOO_LARGE = "Rasm fayli juda katta (20 MB dan oshmasin). Kichikroq rasm yuboring."


@dataclass
class SaveResult:
    work: Optional[core_models.SiteWork]
    created_work: bool
    photo_count: int
    error: str = ""
    duplicate: bool = False


def split_caption(caption):
    """"Oq deraza\nProfil 70 mm" -> ("Oq deraza", "Profil 70 mm"); the title is cut to 120 characters."""
    lines = (caption or "").strip().splitlines()
    if not lines:
        return "", ""
    return lines[0].strip()[:120], "\n".join(lines[1:]).strip()


def _work_for(action):
    """The album's work (created by its first photo) or a new work for a single photo; (work, created)."""
    title, description = split_caption(action.caption)
    defaults = {"title": title or core_models.DEFAULT_WORK_TITLE, "description": description,
                "source": core_models.SiteWork.Source.BOT}
    with transaction.atomic():
        if not action.media_group_id:
            return core_models.SiteWork.objects.create(author_chat_id=action.chat_id, **defaults), True
        work, created = core_models.SiteWork.objects.select_for_update().get_or_create(
            author_chat_id=action.chat_id, telegram_media_group_id=action.media_group_id, defaults=defaults)
        if not created and title and work.title == core_models.DEFAULT_WORK_TITLE:
            work.title, work.description = title, description or work.description
            work.save(update_fields=["title", "slug", "description", "updated_at"])
    return work, created


def _discard_if_empty(work):
    """A work whose every photo failed is deleted: the site never shows an empty work."""
    if not core_models.SiteWorkPhoto.objects.filter(work=work).exists():
        work.delete()
        return None
    return work


def download(api, file_id):
    """(bytes, "") or (None, Uzbek error text)."""
    found = api.get_file(file_id)
    file_path = (found.data or {}).get("file_path") if found.ok and isinstance(found.data, dict) else None
    if not file_path:
        logger.warning("Telegram bot: site photo getFile failed (%s)", found.kind)
        return None, DOWNLOAD_TOO_LARGE if found.kind == KIND_TOO_LARGE else DOWNLOAD_FAILED
    result = api.download_file(file_path)
    if not result.ok:
        logger.warning("Telegram bot: site photo download failed (%s)", result.kind)
        return None, DOWNLOAD_TOO_LARGE if result.kind == KIND_TOO_LARGE else DOWNLOAD_FAILED
    return result.data, ""


def save_from_telegram(action, api) -> SaveResult:
    """One SaveSitePhoto: the author is action.chat_id (an active recipient with can_post_to_site, checked by the
    handler). Returns the work (None when nothing was kept), whether it was created now, its photo count and the
    Uzbek error text of a failed photo."""
    Photo = core_models.SiteWorkPhoto
    existing = Photo.objects.select_related("work").filter(telegram_file_unique_id=action.file_unique_id).first()
    if existing is not None:  # the same update (or the same picture) again: nothing new to save
        work = existing.work
        return SaveResult(work, False, Photo.objects.filter(work=work).count(), duplicate=True)

    work, created = _work_for(action)
    data, error = download(api, action.file_id)
    if data is not None:
        try:
            add_photo(work, BytesIO(data), telegram_file_unique_id=action.file_unique_id)
        except SiteImageError as image_error:
            error = str(image_error)
    work = _discard_if_empty(work)
    count = Photo.objects.filter(work=work).count() if work is not None else 0
    return SaveResult(work, created and work is not None, count, error)


def delete_work(work_id):
    """Deletes the work with its photos (the files go after the commit); returns its title or None."""
    work = core_models.SiteWork.objects.filter(pk=work_id).first()
    if work is None:
        return None
    title = work.title
    work.delete()
    return title
