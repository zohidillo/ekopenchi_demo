"""Site leads go to the usta from day one: every active Telegram recipient who already posts works to the site
(can_post_to_site) gets "Saytdan arizalar keladi". The owner adds himself on "Sozlamalar -> Telegram".
The reverse changes nothing (the flag may have been set by hand since)."""
from django.db import migrations


def flag_site_posters(apps, schema_editor):
    Recipient = apps.get_model("core", "TelegramRecipient")
    Recipient.objects.filter(is_active=True, can_post_to_site=True).update(receives_site_leads=True)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_site_leads"),
    ]

    operations = [
        migrations.RunPython(flag_site_posters, migrations.RunPython.noop),
    ]
