from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

import src.core.models as models
from src.core.storage import public_storage


def delete_public_files(names):
    storage = public_storage()
    for name in names:
        storage.delete(name)


@receiver(post_delete, sender=models.SiteWorkPhoto)
def delete_work_photo_files(sender, instance, **kwargs):
    """photo.delete(), a queryset .delete() and the CASCADE of a deleted work all send post_delete: the three WebP
    files go too. After the commit only, so a rolled-back delete keeps its files."""
    names = instance.file_names()
    if names:
        transaction.on_commit(lambda: delete_public_files(names))
