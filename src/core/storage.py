import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PublicMediaStorage(FileSystemStorage):
    """Work photos of the public site: PUBLIC_MEDIA_ROOT / PUBLIC_MEDIA_URL, read on every use (not at import), so
    override_settings(PUBLIC_MEDIA_ROOT=tmp) in tests and a changed .env.dev both work. Separate from MEDIA_ROOT,
    which holds the waybill PDFs and stays behind the login."""

    @property
    def base_location(self):
        return settings.PUBLIC_MEDIA_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        return settings.PUBLIC_MEDIA_URL


def public_storage():
    """The callable given to ImageField(storage=...): migrations store the reference, not a path."""
    return _public_storage


_public_storage = PublicMediaStorage()
