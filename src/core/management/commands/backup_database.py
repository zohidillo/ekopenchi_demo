import os
import subprocess
import tarfile
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from src.services import telegram

TELEGRAM_MAX_BYTES = 45 * 1024 * 1024  # Telegram bots may send up to 50 MB
MIN_PASSPHRASE_LENGTH = 20


def human_size(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


class Command(BaseCommand):
    help = ("PostgreSQL zaxirasi: pg_dump -Fc -> <dir>/ekopen_<YYYY-MM-DD_HHMM>.dump, pg_restore --list bilan "
            "tekshiradi, BACKUP_KEEP_DAYS kundan eski zaxiralarni o'chiradi. BACKUP_TELEGRAM_CHAT_ID bo'lsa, faylni "
            "BACKUP_PASSPHRASE bilan shifrlab (openssl aes-256-cbc -pbkdf2) Telegram'ga yuboradi. Parollar hech "
            "qachon chop etilmaydi va buyruq qatoriga (argv) yozilmaydi. Saytdagi ish rasmlari (PUBLIC_MEDIA_ROOT) yonida "
            "ekopen_<sana>_public_media.tar.gz bo'lib saqlanadi (Telegram'ga yuborilmaydi).")

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=os.environ.get("BACKUP_DIR", "/backups"),
                            help="Zaxira papkasi (standart: /backups, docker-compose.prod.yml'da ./deploy/backups).")

    def handle(self, *args, **options):
        backup_dir = Path(options["dir"])
        backup_dir.mkdir(parents=True, exist_ok=True)
        keep_days = int(os.environ.get("BACKUP_KEEP_DAYS", "14"))
        chat_id = os.environ.get("BACKUP_TELEGRAM_CHAT_ID", "").strip()
        passphrase = os.environ.get("BACKUP_PASSPHRASE", "")

        dump = self.dump(backup_dir)
        size = dump.stat().st_size
        photos = self.archive_public_media(backup_dir, dump.stem[len("ekopen_"):])
        photos_text = f"sayt rasmlari: {human_size(photos.stat().st_size)}" if photos else "sayt rasmlari: yo'q"
        removed = self.remove_old(backup_dir, keep_days, keep=dump)

        if not chat_id:
            sent = "Telegram: o'chirilgan"
        elif len(passphrase) < MIN_PASSPHRASE_LENGTH:
            self.stdout.write(f"Zaxira: {dump} · {human_size(size)} · tekshirildi · {photos_text} · "
                              f"eski: {removed} o'chirildi")
            raise CommandError("Telegram'ga yuborilmadi: BACKUP_PASSPHRASE yo'q yoki 20 belgidan qisqa "
                               "(shifrlanmagan zaxira hech qachon yuborilmaydi). Lokal zaxira saqlandi.")
        else:
            sent = self.send(dump, int(chat_id), passphrase, size)

        self.stdout.write(f"Zaxira: {dump} · {human_size(size)} · tekshirildi · {photos_text} · "
                          f"eski: {removed} o'chirildi · {sent}")

    def pg_env(self):
        db = settings.DATABASES["default"]
        env = {**os.environ, "PGDATABASE": db["NAME"], "PGUSER": db["USER"], "PGHOST": db["HOST"] or "localhost",
               "PGPORT": str(db.get("PORT") or 5432)}
        env["PGPASSWORD"] = db["PASSWORD"] or ""  # environment, never argv (argv is visible in ps)
        return env

    def dump(self, backup_dir):
        stamp = timezone.localtime().strftime("%Y-%m-%d_%H%M")
        target = backup_dir / f"ekopen_{stamp}.dump"
        partial = backup_dir / f".ekopen_{stamp}.dump.part"
        env = self.pg_env()
        try:
            result = subprocess.run(["pg_dump", "-Fc", "-f", str(partial)], env=env, capture_output=True, text=True)
            if result.returncode != 0:
                raise CommandError(f"pg_dump xato bilan tugadi ({result.returncode}): {result.stderr.strip()[-500:]}")
            if partial.stat().st_size == 0:
                raise CommandError("pg_dump bo'sh fayl yozdi.")
            check = subprocess.run(["pg_restore", "--list", str(partial)], env=env, capture_output=True, text=True)
            if check.returncode != 0:
                raise CommandError(f"pg_restore --list zaxirani o'qiy olmadi: {check.stderr.strip()[-500:]}")
            os.replace(partial, target)
        finally:
            if partial.exists():
                partial.unlink()
        os.chmod(target, 0o600)
        return target

    def archive_public_media(self, backup_dir, stamp):
        """The public site's work photos (PUBLIC_MEDIA_ROOT) as <dir>/ekopen_<stamp>_public_media.tar.gz, kept as
        long as the dumps. None when there is no photo yet. Never sent to Telegram (photos add up to many MB)."""
        root = Path(settings.PUBLIC_MEDIA_ROOT)
        if not root.is_dir() or not any(path.is_file() for path in root.rglob("*")):
            return None
        target = backup_dir / f"ekopen_{stamp}_public_media.tar.gz"
        partial = backup_dir / f".ekopen_{stamp}_public_media.tar.gz.part"
        try:
            with tarfile.open(partial, "w:gz") as archive:
                archive.add(root, arcname="public_media")
            os.replace(partial, target)
        finally:
            if partial.exists():
                partial.unlink()
        os.chmod(target, 0o600)
        return target

    def remove_old(self, backup_dir, keep_days, keep):
        limit = time.time() - keep_days * 86400
        removed = 0
        for path in (list(backup_dir.glob("ekopen_*.dump")) + list(backup_dir.glob("ekopen_*.dump.enc"))
                     + list(backup_dir.glob("ekopen_*_public_media.tar.gz"))):
            if path != keep and path.stat().st_mtime < limit:
                path.unlink()
                removed += 1
        return removed

    def send(self, dump, chat_id, passphrase, size):
        encrypted = dump.with_name(dump.name + ".enc")
        env = {**{k: v for k, v in os.environ.items() if k != "PGPASSWORD"}, "BACKUP_PASSPHRASE": passphrase}
        try:
            # -pass env:NAME: openssl reads the passphrase from the environment, not from argv
            result = subprocess.run(
                ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-in", str(dump), "-out", str(encrypted),
                 "-pass", "env:BACKUP_PASSPHRASE"], env=env, capture_output=True, text=True)
            if result.returncode != 0:
                self.stderr.write("OGOHLANTIRISH: shifrlab bo'lmadi, Telegram'ga yuborilmadi (lokal zaxira saqlandi).")
                return "Telegram: shifrlash xatosi"
            encrypted_size = encrypted.stat().st_size
            if encrypted_size > TELEGRAM_MAX_BYTES:
                self.stderr.write(f"OGOHLANTIRISH: shifrlangan zaxira {human_size(encrypted_size)} — 45 MB dan katta, "
                                  "Telegram'ga yuborilmadi (lokal zaxira saqlandi).")
                return "Telegram: juda katta"
            caption = f"Ekopen zaxira · {timezone.localtime():%Y-%m-%d %H:%M} · {human_size(size)}"
            if os.environ.get("BACKUP_DRY_SEND") == "1":
                return f"Telegram: sinov (yuborilmadi, {encrypted.name}, {human_size(encrypted_size)})"
            ok, error = telegram.send_document(chat_id, str(encrypted), caption, mime_type="application/octet-stream")
            if not ok:
                self.stderr.write(f"OGOHLANTIRISH: Telegram'ga yuborilmadi: {error} (lokal zaxira saqlandi).")
                return "Telegram: xato"
            return "Telegram: yuborildi"
        finally:
            if encrypted.exists():
                encrypted.unlink()
