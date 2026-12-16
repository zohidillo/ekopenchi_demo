"""VPS deploy: the backup_database command (pg_dump/pg_restore/openssl are replaced by a fake subprocess.run)."""
import io
import os
import re
import shutil
import tarfile
import tempfile
import time
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from src.core.management.commands import backup_database

DB_PASSWORD = "db-parol-SIR-7781"
PASSPHRASE = "zaxira-paroli-SIR-0042-uzun"


class FakeTools:
    """Records every command line and environment; writes the files pg_dump and openssl would write."""

    def __init__(self, restore_ok=True):
        self.calls = []
        self.restore_ok = restore_ok

    def __call__(self, argv, env=None, **kwargs):
        self.calls.append((list(argv), dict(env or {})))
        if argv[0] == "pg_dump":
            Path(argv[argv.index("-f") + 1]).write_bytes(b"PGDMP fake custom-format dump")
        elif argv[0] == "openssl":
            Path(argv[argv.index("-out") + 1]).write_bytes(b"Salted__ encrypted")
        elif argv[0] == "pg_restore" and not self.restore_ok:
            return mock.Mock(returncode=1, stdout="", stderr="pg_restore: error: input file is not a valid archive")
        return mock.Mock(returncode=0, stdout="", stderr="")

    def programs(self):
        return [argv[0] for argv, _ in self.calls]


class BackupCommandTests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        env = {"BACKUP_KEEP_DAYS": "14", "BACKUP_TELEGRAM_CHAT_ID": "", "BACKUP_PASSPHRASE": "", "BACKUP_DRY_SEND": ""}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        db = mock.patch.dict(settings.DATABASES["default"], {"PASSWORD": DB_PASSWORD})
        db.start()
        self.addCleanup(db.stop)
        # no site photos unless a test adds some (the developer's own public_media/ must not leak in)
        self.public_media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.public_media, True)
        media = override_settings(PUBLIC_MEDIA_ROOT=self.public_media)
        media.enable()
        self.addCleanup(media.disable)

    def run_backup(self, tools, **env):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(backup_database.subprocess, "run", tools):
            call_command("backup_database", "--dir", self.dir, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def files(self):
        return sorted(p.name for p in Path(self.dir).iterdir())

    def test_backup_command_writes_and_verifies(self):
        old = Path(self.dir, "ekopen_2020-01-01_0230.dump")
        old.write_bytes(b"old")
        os.utime(old, (time.time() - 20 * 86400,) * 2)
        recent = Path(self.dir, "ekopen_2020-01-10_0230.dump")
        recent.write_bytes(b"recent")
        tools = FakeTools()

        out, _ = self.run_backup(tools)

        new = [name for name in self.files() if name not in (recent.name,)]
        self.assertEqual(len(new), 1)
        self.assertRegex(new[0], r"^ekopen_\d{4}-\d{2}-\d{2}_\d{4}\.dump$")
        self.assertEqual(os.stat(Path(self.dir, new[0])).st_mode & 0o777, 0o600)
        self.assertFalse(old.exists())  # older than BACKUP_KEEP_DAYS
        self.assertTrue(recent.exists())
        self.assertEqual(tools.programs(), ["pg_dump", "pg_restore"])
        self.assertEqual(tools.calls[0][0][:2], ["pg_dump", "-Fc"])
        self.assertEqual(tools.calls[1][0][:2], ["pg_restore", "--list"])
        self.assertIn("tekshirildi", out)
        self.assertIn("eski: 1 o'chirildi", out)
        self.assertIn("Telegram: o'chirilgan", out)

    def test_site_photos_archived_next_to_the_dump_and_kept_like_it(self):
        out, _ = self.run_backup(FakeTools())
        self.assertIn("sayt rasmlari: yo'q", out)
        self.assertFalse([name for name in self.files() if name.endswith(".tar.gz")])

        Path(self.public_media, "works", "2026", "10").mkdir(parents=True)
        Path(self.public_media, "works", "2026", "10", "a.webp").write_bytes(b"RIFF....WEBP")
        old = Path(self.dir, "ekopen_2020-01-01_0230_public_media.tar.gz")
        old.write_bytes(b"old")
        os.utime(old, (time.time() - 20 * 86400,) * 2)
        out, _ = self.run_backup(FakeTools())
        (archive,) = [name for name in self.files() if name.endswith("_public_media.tar.gz")]
        self.assertRegex(archive, r"^ekopen_\d{4}-\d{2}-\d{2}_\d{4}_public_media\.tar\.gz$")
        self.assertEqual(os.stat(Path(self.dir, archive)).st_mode & 0o777, 0o600)
        with tarfile.open(Path(self.dir, archive)) as tar:
            self.assertIn("public_media/works/2026/10/a.webp", tar.getnames())
        self.assertIn("sayt rasmlari:", out)
        self.assertFalse(old.exists())

    def test_backup_fails_when_pg_restore_cannot_read_it(self):
        with self.assertRaisesMessage(CommandError, "pg_restore --list"):
            self.run_backup(FakeTools(restore_ok=False))
        self.assertEqual(self.files(), [])  # no half-checked file is left behind

    def test_backup_refuses_to_send_without_passphrase(self):
        tools = FakeTools()
        with mock.patch.object(backup_database.telegram, "send_document") as send:
            with self.assertRaisesMessage(CommandError, "BACKUP_PASSPHRASE"):
                self.run_backup(tools, BACKUP_TELEGRAM_CHAT_ID="123456", BACKUP_PASSPHRASE="")
            with self.assertRaisesMessage(CommandError, "BACKUP_PASSPHRASE"):
                self.run_backup(tools, BACKUP_TELEGRAM_CHAT_ID="123456", BACKUP_PASSPHRASE="qisqa")
        send.assert_not_called()
        self.assertNotIn("openssl", tools.programs())
        self.assertTrue(all(name.endswith(".dump") for name in self.files()))  # the local backup is kept

    def test_backup_keeps_file_when_telegram_fails(self):
        tools = FakeTools()
        with mock.patch.object(backup_database.telegram, "send_document", return_value=(False, "Internet yo'q")) as send:
            out, err = self.run_backup(tools, BACKUP_TELEGRAM_CHAT_ID="123456", BACKUP_PASSPHRASE=PASSPHRASE)
        send.assert_called_once()
        chat_id, path, caption = send.call_args.args
        self.assertEqual(chat_id, 123456)
        self.assertTrue(path.endswith(".dump.enc"))
        self.assertRegex(caption, r"^Ekopen zaxira · \d{4}-\d{2}-\d{2} \d{2}:\d{2} · [\d.]+ (B|KB|MB)$")
        self.assertIn("Telegram'ga yuborilmadi", err)
        self.assertIn("Telegram: xato", out)
        files = self.files()
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith(".dump"))  # the encrypted copy is removed, the dump stays

    def test_backup_too_large_for_telegram_is_not_sent(self):
        with mock.patch.object(backup_database, "TELEGRAM_MAX_BYTES", 5), \
                mock.patch.object(backup_database.telegram, "send_document") as send:
            out, err = self.run_backup(FakeTools(), BACKUP_TELEGRAM_CHAT_ID="123456", BACKUP_PASSPHRASE=PASSPHRASE)
        send.assert_not_called()
        self.assertIn("45 MB dan katta", err)
        self.assertIn("Telegram: juda katta", out)

    def test_backup_never_logs_secrets(self):
        tools = FakeTools()
        with mock.patch.object(backup_database.telegram, "send_document", return_value=(True, "")):
            out, err = self.run_backup(tools, BACKUP_TELEGRAM_CHAT_ID="123456", BACKUP_PASSPHRASE=PASSPHRASE)
        self.assertIn("Telegram: yuborildi", out)
        for argv, env in tools.calls:
            joined = " ".join(argv)
            self.assertNotIn(DB_PASSWORD, joined)
            self.assertNotIn(PASSPHRASE, joined)
            if argv[0].startswith("pg_"):
                self.assertEqual(env.get("PGPASSWORD"), DB_PASSWORD)
            else:
                self.assertNotIn("PGPASSWORD", env)  # openssl does not get the database password
        openssl = next(argv for argv, _ in tools.calls if argv[0] == "openssl")
        self.assertEqual(openssl[openssl.index("-pass") + 1], "env:BACKUP_PASSPHRASE")
        self.assertTrue({"-aes-256-cbc", "-pbkdf2", "-salt"} <= set(openssl))
        for text in (out, err):
            self.assertNotIn(DB_PASSWORD, text)
            self.assertNotIn(PASSPHRASE, text)
        self.assertFalse(re.search(r"\.enc$", " ".join(self.files())))
