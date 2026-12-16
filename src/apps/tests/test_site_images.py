"""src/services/site_images.py: re-encoding (EXIF/GPS gone), formats, limits and add_photo()."""
import os
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import ExifTags, Image, ImageDraw

import src.core.models as core_models
from src.apps.tests.test_public_site_routing import PublicMediaTestMixin
from src.services import site_images
from src.services.site_images import SiteImageError, add_photo, process_upload


def photo_like(width, height):
    """A deterministic picture with gradients, shapes and fine texture: compresses roughly like a real photo."""
    img = Image.radial_gradient("L").resize((width, height))
    img = Image.merge("RGB", (img, img.transpose(Image.Transpose.FLIP_LEFT_RIGHT), img.rotate(90).resize((width, height))))
    draw = ImageDraw.Draw(img)
    step = max(width // 40, 4)
    for x in range(0, width, step):
        for y in range(0, height, step):
            shade = (x * 7 + y * 13) % 255
            draw.rectangle([x, y, x + step // 2, y + step // 3], fill=(shade, 255 - shade, (shade * 3) % 255))
    noise = Image.effect_noise((width, height), 40).convert("RGB")
    return Image.blend(img, noise, 0.18)


def jpeg_with_gps(width=400, height=300, orientation=None):
    img = photo_like(width, height)
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "PhoneMaker"
    if orientation:
        exif[ExifTags.Base.Orientation] = orientation
    exif[ExifTags.IFD.GPSInfo] = {
        ExifTags.GPS.GPSLatitudeRef: "N", ExifTags.GPS.GPSLatitude: (40.0, 47.0, 1.5),
        ExifTags.GPS.GPSLongitudeRef: "E", ExifTags.GPS.GPSLongitude: (72.0, 20.0, 3.25),
    }
    buffer = BytesIO()
    img.save(buffer, "JPEG", quality=92, exif=exif)
    return buffer.getvalue()


def upload(data, name="photo.jpg", content_type="image/jpeg"):
    return SimpleUploadedFile(name, data, content_type=content_type)


def png_bytes(img):
    buffer = BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()


def opened(content_file):
    return Image.open(BytesIO(content_file.read()))


class ProcessUploadTests(TestCase):
    def test_jpeg_with_gps_becomes_three_webp_without_exif(self):
        source = jpeg_with_gps(3000, 2000)
        self.assertTrue(Image.open(BytesIO(source)).getexif().get_ifd(ExifTags.IFD.GPSInfo))  # the input really has GPS
        result = process_upload(upload(source))
        self.assertEqual((result.width, result.height), (1600, 1067))
        for content, side in ((result.large, 1600), (result.medium, 900), (result.small, 480)):
            with self.subTest(side=side):
                img = opened(content)
                self.assertEqual(img.format, "WEBP")
                self.assertEqual(max(img.size), side)
                self.assertEqual(len(img.getexif()), 0)
                self.assertNotIn("exif", img.info)
                self.assertNotIn(b"PhoneMaker", content.file.getvalue())
                self.assertRegex(content.name, r"^[0-9a-f]{32}\.webp$")
        self.assertEqual(len({result.large.name, result.medium.name, result.small.name}), 3)

    def test_orientation_is_applied_and_small_images_are_not_upscaled(self):
        result = process_upload(upload(jpeg_with_gps(400, 300, orientation=6)))
        self.assertEqual((result.width, result.height), (300, 400))  # rotated by EXIF, then EXIF dropped
        self.assertEqual(opened(result.small).size, (300, 400))

    def test_png_with_transparency_is_flattened_on_white(self):
        img = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
        ImageDraw.Draw(img).rectangle([0, 0, 99, 99], fill=(200, 0, 0, 255))
        result = process_upload(upload(png_bytes(img), "logo.png", "image/png"))
        large = opened(result.large).convert("RGB")
        self.assertEqual(large.mode, "RGB")
        self.assertGreater(min(large.getpixel((180, 50))), 245)  # was transparent: now white
        red = large.getpixel((20, 50))
        self.assertGreater(red[0], 150)
        self.assertLess(red[1], 60)

    def test_palette_png_and_webp_input_are_accepted(self):
        palette = Image.new("P", (50, 40), 3)
        palette.info["transparency"] = 3
        self.assertEqual(process_upload(upload(png_bytes(palette), "p.png")).width, 50)
        buffer = BytesIO()
        photo_like(120, 80).save(buffer, "WEBP")
        self.assertEqual(process_upload(upload(buffer.getvalue(), "x.webp", "image/webp")).width, 120)

    def test_text_file_named_jpg_and_other_formats_are_rejected(self):
        gif = BytesIO()
        Image.new("RGB", (10, 10)).save(gif, "GIF")
        for data in (b"just some text, not a picture", gif.getvalue(), b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00"):
            with self.subTest(data=data[:12]):
                with self.assertRaises(SiteImageError) as caught:
                    process_upload(upload(data))
                self.assertEqual(str(caught.exception), "Faqat JPG, PNG yoki WebP rasm yuboring.")

    def test_huge_dimensions_and_huge_files_are_rejected(self):
        self.assertEqual(Image.MAX_IMAGE_PIXELS, 40_000_000)
        for size in ((8000, 6000), (12000, 9000)):  # 48 MP (over the limit) and 108 MP (a decompression bomb)
            with self.subTest(size=size):
                with self.assertRaises(SiteImageError) as caught:
                    process_upload(upload(png_bytes(Image.new("1", size)), "big.png"))
                self.assertIn("40 megapiksel", str(caught.exception))
        with self.assertRaises(SiteImageError) as caught:
            process_upload(upload(png_bytes(Image.new("1", (5000, 4000))), "20mp.png"))  # fine as JPEG, not as PNG
        self.assertIn("PNG/WebP rasm 8 megapikseldan", str(caught.exception))
        big = upload(b"0" * 10, "big.jpg")
        big.size = site_images.MAX_UPLOAD_BYTES + 1
        with self.assertRaises(SiteImageError) as caught:
            process_upload(big)
        self.assertIn("20 MB", str(caught.exception))


class AddPhotoTests(PublicMediaTestMixin, TestCase):
    def test_first_photo_is_cover_positions_grow_and_files_are_stored(self):
        work = core_models.SiteWork.objects.create(title="Ish")
        first = add_photo(work, upload(jpeg_with_gps()))
        second = add_photo(work, upload(jpeg_with_gps()))
        self.assertTrue(first.is_cover)
        self.assertFalse(second.is_cover)
        self.assertEqual((first.position, second.position), (0, 1))
        for name in first.file_names() + second.file_names():
            self.assertRegex(name, r"^works/\d{4}/\d{2}/[0-9a-f]{32}\.webp$")
            self.assertTrue(os.path.isfile(os.path.join(self.public_media_root, name)))
        self.assertTrue(first.image_small.url.startswith("/public-media/works/"))

    def test_same_telegram_file_twice_creates_one_photo(self):
        work = core_models.SiteWork.objects.create(title="Ish")
        first = add_photo(work, upload(jpeg_with_gps()), telegram_file_unique_id="AgADxyz")
        with self.assertNumQueries(1):  # found by file_unique_id: not decoded, not stored again
            again = add_photo(work, upload(b"not even read"), telegram_file_unique_id="AgADxyz")
        self.assertEqual(again.pk, first.pk)
        self.assertEqual(core_models.SiteWorkPhoto.objects.count(), 1)
        stored = sum(len(files) for _root, _dirs, files in os.walk(self.public_media_root))
        self.assertEqual(stored, 3)

    def test_rejected_image_stores_nothing(self):
        work = core_models.SiteWork.objects.create(title="Ish")
        with self.assertRaises(SiteImageError):
            add_photo(work, upload(b"text"))
        self.assertFalse(core_models.SiteWorkPhoto.objects.exists())
        self.assertEqual(sum(len(files) for _root, _dirs, files in os.walk(self.public_media_root)), 0)
