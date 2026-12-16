import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import InterfaceError, OperationalError

from src.services.telegram_bot.runner import LOCK_BUSY_SLEEP, BotRunner, SingleInstanceLock

logger = logging.getLogger("src.services.telegram_bot.runner")


class Command(BaseCommand):
    help = ("Telegram bot (long polling): customers menu, waybill PDFs and the daily report. "
            "Runs as the docker service 'bot'; never inside gunicorn.")

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true",
                            help="One iteration (one getUpdates + the daily report check), then exit.")

    def handle(self, *args, once=False, **options):
        if getattr(settings, "ERP_DEMO", False):
            raise CommandError("The real Telegram bot cannot run in demo settings.")
        runner = BotRunner()
        if once:
            wait = runner.run_once()
            self.stdout.write(f"Bitta aylanish tugadi (keyingisigacha kutish: {wait} s)")
            return

        lock = SingleInstanceLock()
        while True:
            try:
                acquired = lock.acquire()
                break
            except (OperationalError, InterfaceError):
                logger.warning("Telegram bot: database unavailable at start, retrying in 10 s")
                time.sleep(10)
        if not acquired:
            # another bot process already runs on this database; docker "restart: unless-stopped" retries later
            logger.error("Telegram bot: another bot process is running on this database, exiting in %s s",
                         LOCK_BUSY_SLEEP)
            time.sleep(LOCK_BUSY_SLEEP)
            return
        runner.lock = lock
        try:
            runner.run_forever()
        finally:
            lock.close()
