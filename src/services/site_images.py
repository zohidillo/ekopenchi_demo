"""Work photos of the public site: every upload (bot or CRM) is decoded and re-encoded to three WebP sizes.

Re-encoding without passing EXIF drops the camera data and the GPS position; the file names are random UUIDs.
Only JPEG, PNG and WebP are accepted (HEIC from an iPhone is not: the usta sends it "as photo", which Telegram
turns into JPEG). JPEG is decoded at a reduced scale (draft) so a 12 MP photo fits the 1 GB server."""
import uuid
import warnings
from dataclasses import dataclass
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Max
from PIL import Image, ImageOps, UnidentifiedImageError

import src.core.models as core_models
from src.core.storage import public_storage

Image.MAX_IMAGE_PIXELS = 40_000_000

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
# PNG and WebP cannot be decoded at a reduced scale like JPEG: measured peak over Django's own memory is ~85 MB for
# an 8 MP RGBA PNG and ~150 MB for 16 MP, too much for the bot container (256 MB). A 12 MP JPEG adds ~35 MB.
NON_JPEG_MAX_PIXELS = 8_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
# (field, long side px, WebP quality)
SIZES = (("image_large", 1600, 80), ("image_medium", 900, 78), ("image_small", 480, 75))
WEBP_METHOD = 4

FORMAT_ERROR = "Faqat JPG, PNG yoki WebP rasm yuboring."
TOO_BIG_FILE_ERROR = "Rasm fayli juda katta (20 MB dan oshmasin). Kichikroq rasm yuboring."
TOO_MANY_PIXELS_ERROR = "Rasm o'lchami juda katta (40 megapikseldan oshmasin). Kichikroq rasm yuboring."
TOO_MANY_PIXELS_PNG_ERROR = "PNG/WebP rasm 8 megapikseldan oshmasin. Rasmni JPG qilib yoki oddiy rasm sifatida yuboring."
BROKEN_ERROR = "Rasm fayli buzilgan yoki to'liq yuklanmagan. Qaytadan yuboring."


class SiteImageError(Exception):
    """A user-facing Uzbek message: str(error) is shown as is (bot reply, form field error)."""


@dataclass
class ProcessedImage:
    large: ContentFile
    medium: ContentFile
    small: ContentFile
    width: int
    height: int


def _size_of(fileobj):
    size = getattr(fileobj, "size", None)
    if isinstance(size, int):
        return size
    position = fileobj.tell()
    fileobj.seek(0, 2)
    size = fileobj.tell()
    fileobj.seek(position)
    return size


def _flatten_to_rgb(img):
    """PNG/WebP transparency on white (WebP of the site has no alpha); everything else straight to RGB."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img if img.mode == "RGB" else img.convert("RGB")


def _webp(img, quality):
    buffer = BytesIO()
    img.save(buffer, "WEBP", quality=quality, method=WEBP_METHOD)  # no exif=: nothing of the original travels on
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.webp")


def process_upload(fileobj) -> ProcessedImage:
    if _size_of(fileobj) > MAX_UPLOAD_BYTES:
        raise SiteImageError(TOO_BIG_FILE_ERROR)
    if hasattr(fileobj, "seek"):
        fileobj.seek(0)
    try:
        with warnings.catch_warnings():
            # over MAX_IMAGE_PIXELS Pillow only warns (it raises at twice the limit): both are refused here
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            source = img = Image.open(fileobj)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise SiteImageError(TOO_MANY_PIXELS_ERROR) from error
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise SiteImageError(FORMAT_ERROR) from error
    try:
        if img.format not in ALLOWED_FORMATS:
            raise SiteImageError(FORMAT_ERROR)
        width, height = img.size
        if width * height > Image.MAX_IMAGE_PIXELS:
            raise SiteImageError(TOO_MANY_PIXELS_ERROR)
        if img.format != "JPEG" and width * height > NON_JPEG_MAX_PIXELS:
            raise SiteImageError(TOO_MANY_PIXELS_PNG_ERROR)
        if img.format == "JPEG":
            # DCT scaling: the smallest decode that still covers the large size (4000x3000 decodes at 2000x1500)
            scale = SIZES[0][1] / max(width, height)
            if scale < 1:
                img.draft("RGB", (int(width * scale) + 1, int(height * scale) + 1))
        try:
            img.load()
            ImageOps.exif_transpose(img, in_place=True)
            if img.mode == "P":
                img = img.convert("RGBA" if "transparency" in img.info else "RGB")
            img.thumbnail((SIZES[0][1], SIZES[0][1]), Image.LANCZOS)  # scaled down before flattening the alpha
            img = _flatten_to_rgb(img)
        except Image.DecompressionBombError as error:
            raise SiteImageError(TOO_MANY_PIXELS_ERROR) from error
        except (OSError, ValueError, SyntaxError) as error:
            raise SiteImageError(BROKEN_ERROR) from error

        files = []
        for _field, side, quality in SIZES:
            img.thumbnail((side, side), Image.LANCZOS)  # each size from the one before; never upscales
            if not files:
                width, height = img.size
            files.append(_webp(img, quality))
        return ProcessedImage(*files, width=width, height=height)
    finally:
        source.close()


def _store(processed):
    """Writes the three files to the public storage; returns {field: stored name}."""
    storage = public_storage()
    names = {}
    for (field, _side, _quality), content in zip(SIZES, (processed.large, processed.medium, processed.small)):
        model_field = core_models.SiteWorkPhoto._meta.get_field(field)
        names[field] = storage.save(model_field.generate_filename(None, content.name), content)
    return names


def _remove(names):
    storage = public_storage()
    for name in names.values():
        storage.delete(name)


def add_photo(work, fileobj, telegram_file_unique_id=None):
    """Re-encodes one upload and adds it to the work (the first photo becomes the cover). The same Telegram file
    (file_unique_id) is never saved twice: the existing photo is returned instead. Raises SiteImageError."""
    if telegram_file_unique_id:
        existing = core_models.SiteWorkPhoto.objects.filter(telegram_file_unique_id=telegram_file_unique_id).first()
        if existing is not None:
            return existing
    return add_processed_photo(work, process_upload(fileobj), telegram_file_unique_id)


def add_processed_photo(work, processed, telegram_file_unique_id=None):
    """Stores an already processed image (the CRM form decodes every file first, to report errors per file)."""
    Photo = core_models.SiteWorkPhoto
    names = _store(processed)
    try:
        with transaction.atomic():
            # the work row lock orders concurrent uploads to one work (position and the single cover)
            core_models.SiteWork.objects.select_for_update().filter(pk=work.pk).values_list("pk").first()
            photos = Photo.objects.filter(work=work)
            has_cover = photos.filter(is_cover=True).exists()
            last = photos.aggregate(last=Max("position"))["last"]
            return Photo.objects.create(
                work=work, width=processed.width, height=processed.height,
                position=0 if last is None else last + 1, is_cover=not has_cover,
                telegram_file_unique_id=telegram_file_unique_id or None, **names)
    except IntegrityError:
        _remove(names)
        existing = Photo.objects.filter(telegram_file_unique_id=telegram_file_unique_id).first() \
            if telegram_file_unique_id else None
        if existing is None:
            raise
        return existing  # the same Telegram photo arrived twice at once
    except Exception:
        _remove(names)
        raise


def set_cover(photo):
    """Makes this photo the cover of its work (the old cover is unset first: one cover per work)."""
    with transaction.atomic():
        core_models.SiteWorkPhoto.objects.filter(work_id=photo.work_id, is_cover=True).exclude(pk=photo.pk).update(
            is_cover=False)
        core_models.SiteWorkPhoto.objects.filter(pk=photo.pk).update(is_cover=True)


def delete_photo(photo):
    """Deletes one photo (its files go after the commit); when it was the cover, the next photo becomes the cover."""
    with transaction.atomic():
        was_cover = photo.is_cover
        work_id = photo.work_id
        photo.delete()
        if was_cover:
            following = core_models.SiteWorkPhoto.objects.filter(work_id=work_id).order_by("position", "id").first()
            if following is not None:
                core_models.SiteWorkPhoto.objects.filter(pk=following.pk).update(is_cover=True)


def move_photo(photo, step):
    """Swaps the photo with its neighbour on the left (step -1) or the right (+1); the positions become 0..n-1."""
    with transaction.atomic():
        core_models.SiteWork.objects.select_for_update().filter(pk=photo.work_id).values_list("pk").first()
        photos = list(core_models.SiteWorkPhoto.objects.filter(work_id=photo.work_id).order_by("position", "id"))
        index = next(i for i, p in enumerate(photos) if p.pk == photo.pk)
        target = index + step
        if 0 <= target < len(photos):
            photos[index], photos[target] = photos[target], photos[index]
        for position, item in enumerate(photos):
            if item.position != position:
                core_models.SiteWorkPhoto.objects.filter(pk=item.pk).update(position=position)
