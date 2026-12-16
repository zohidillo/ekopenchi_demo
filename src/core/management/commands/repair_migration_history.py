from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.migrations.loader import MigrationLoader

APP = "core"
OLD_0005 = "0005_alter_customer_options_alter_product_options"
NEW_0005 = "0005_alter_customer_options_alter_product_options_and_more"
OLD_0006 = "0006_alter_product_options_alter_productcategory_options_and_more"
REQUIRED_COLUMNS = (("products", "order_num"), ("product_category", "order_num"))

SELECT_ROWS_SQL = "SELECT name FROM django_migrations WHERE app = %s AND name IN (%s, %s, %s)"
SELECT_APP_ROWS_SQL = "SELECT name FROM django_migrations WHERE app = %s ORDER BY id"
COLUMN_EXISTS_SQL = (
    "SELECT 1 FROM information_schema.columns "
    "WHERE table_schema = current_schema() AND table_name = %s AND column_name = %s"
)
RENAME_ROW_SQL = "UPDATE django_migrations SET name = %s WHERE app = %s AND name = %s"
DELETE_ROW_SQL = "DELETE FROM django_migrations WHERE app = %s AND name = %s"


class Command(BaseCommand):
    help = (
        "Repairs the diverged 'core' migration history of databases that were migrated with "
        "locally generated migration files (old 0005/0006 names). It only renames/deletes rows "
        "in django_migrations, it never touches data tables. Run it once BEFORE 'migrate'. "
        "Use --dry-run first to see the SQL without changing anything."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print every SQL statement that would run and change nothing.",
        )

    def handle(self, *args, **options):
        self.dry_run = options["dry_run"]
        if self.dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN: nothing will be changed."))

        with transaction.atomic():
            with connection.cursor() as cursor:
                if "django_migrations" not in connection.introspection.table_names(cursor):
                    self.stdout.write("Table django_migrations not found (fresh database), nothing to do.")
                    return
                cursor.execute(SELECT_ROWS_SQL, [APP, OLD_0005, NEW_0005, OLD_0006])
                found = {row[0] for row in cursor.fetchall()}
                self.repair(cursor, found)

        self.report()

    def repair(self, cursor, found):
        has_old_0005 = OLD_0005 in found
        has_new_0005 = NEW_0005 in found
        has_old_0006 = OLD_0006 in found

        if has_new_0005 and not has_old_0005 and not has_old_0006:
            self.stdout.write(self.style.SUCCESS("History already correct, nothing to do."))
            return

        if has_old_0005:
            missing = []
            for table, column in REQUIRED_COLUMNS:
                cursor.execute(COLUMN_EXISTS_SQL, [table, column])
                if cursor.fetchone() is None:
                    missing.append(f"{table}.{column}")
            if missing:
                raise CommandError(
                    f"Column(s) missing in the database: {', '.join(missing)}. "
                    "The old history cannot be mapped to the new one safely. Nothing was changed."
                )

            if has_new_0005:
                self.run_sql(cursor, DELETE_ROW_SQL, [APP, OLD_0005])
            else:
                self.run_sql(cursor, RENAME_ROW_SQL, [NEW_0005, APP, OLD_0005])
            if has_old_0006:
                self.run_sql(cursor, DELETE_ROW_SQL, [APP, OLD_0006])

            if not self.dry_run:
                self.stdout.write(self.style.SUCCESS("History repaired."))
            return

        if has_old_0006:
            raise CommandError(
                f"Unexpected migration state: '{OLD_0006}' is recorded but '{OLD_0005}' is not. "
                "Nothing was changed."
            )

        self.stdout.write(f"Rows found: {sorted(found) or 'none'}")
        self.stdout.write(self.style.WARNING("Unknown state, nothing changed."))

    def run_sql(self, cursor, sql, params):
        if self.dry_run:
            self.stdout.write(f"[dry-run] {sql}  params={params}")
            return
        cursor.execute(sql, params)
        self.stdout.write(f"[done] {sql}  params={params}  rows={cursor.rowcount}")

    def report(self):
        loader = MigrationLoader(connection, ignore_no_migrations=True)
        orphans = sorted(key for key in loader.applied_migrations if key not in loader.disk_migrations)
        for app, name in orphans:
            self.stdout.write(self.style.WARNING(f"WARNING orphan row (no file on disk): {app}.{name}"))

        with connection.cursor() as cursor:
            cursor.execute(SELECT_APP_ROWS_SQL, [APP])
            rows = [row[0] for row in cursor.fetchall()]
        self.stdout.write(f"Rows of '{APP}' in django_migrations:")
        for name in rows:
            self.stdout.write(f"  {APP} | {name}")
