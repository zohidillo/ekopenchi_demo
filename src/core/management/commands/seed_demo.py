from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from src.core import models as core
from src.documents import models as docs


MARKER_TABLE = "portfolio_demo_seed"
SEED_LOCK = 302584497
PRESERVED_TABLES = {"auth_permission", "django_content_type"}


def verify_database(cursor):
    cursor.execute(
        "SELECT current_database(), session_user, "
        "shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = current_database()"
    )
    expected = (settings.DEMO_DB_NAME, settings.DEMO_DB_USER, settings.DEMO_DB_MARKER)
    if cursor.fetchone() != expected:
        raise CommandError("The database identity and provisioning marker must match the isolated demo.")


def seed_state(cursor):
    cursor.execute("SELECT to_regclass(%s)", [MARKER_TABLE])
    if cursor.fetchone()[0] is None:
        return None
    cursor.execute(f"SELECT version FROM {MARKER_TABLE} WHERE singleton")
    row = cursor.fetchone()
    return row[0] if row else None


def clear_demo_rows(cursor):
    tables = connection.introspection.django_table_names(only_existing=True)
    targets = sorted(set(tables) - PRESERVED_TABLES)
    # Retain sequences so a stale JWT or old media link can't acquire a newly seeded record's identity.
    # A foreign key from an unmanaged table makes PostgreSQL reject this batch rather than deleting it.
    if targets:
        quoted = ", ".join(connection.ops.quote_name(table) for table in targets)
        cursor.execute(f"TRUNCATE TABLE {quoted} CONTINUE IDENTITY")


class Command(BaseCommand):
    help = "Load realistic synthetic records into the dedicated Ekopen portfolio database."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Replace the previously seeded demo dataset.")

    def handle(self, *args, reset=False, **options):
        if settings.SETTINGS_MODULE != "config.settings.demo" or not getattr(settings, "ERP_DEMO", False):
            raise CommandError("seed_demo requires config.settings.demo.")
        db = connection.settings_dict
        if connection.vendor != "postgresql" or db["NAME"] != settings.DEMO_DB_NAME or db["USER"] != settings.DEMO_DB_USER:
            raise CommandError("seed_demo requires the dedicated PostgreSQL database and role.")

        from src.services.demo_data import VERSION, build_dataset, warm_waybills

        with transaction.atomic(), connection.cursor() as cursor:
            verify_database(cursor)
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [SEED_LOCK])
            state = seed_state(cursor)
            if state is not None and not reset:
                waybills = list(docs.DocOrder.objects.filter(is_completed=True).order_by("-pk")
                                .values_list("pk", flat=True)[:8])
                transaction.on_commit(lambda: warm_waybills(waybills))
                self.stdout.write("Demo data is already initialized.")
                return
            if state is None and reset:
                raise CommandError("There is no previous seed to reset. Run seed_demo first.")
            if state is None:
                occupied = (core.CustomUser, core.Customer, core.Product, docs.DocOrder, docs.DocPurchase)
                if any(model.objects.exists() for model in occupied):
                    raise CommandError("The uninitialized demo database already contains business records.")
                cursor.execute(
                    f"CREATE TABLE {MARKER_TABLE} (singleton boolean PRIMARY KEY CHECK (singleton), version integer NOT NULL)"
                )
            else:
                clear_demo_rows(cursor)
            waybills = build_dataset()
            cursor.execute(
                f"INSERT INTO {MARKER_TABLE} VALUES (TRUE, %s) "
                "ON CONFLICT (singleton) DO UPDATE SET version = EXCLUDED.version",
                [VERSION],
            )
        count = warm_waybills(waybills)
        self.stdout.write(self.style.SUCCESS(f"Demo data loaded. {count} waybill PDFs ready."))
