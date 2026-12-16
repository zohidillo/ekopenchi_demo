from decimal import Decimal

from django.core.management.base import BaseCommand

import src.core.models as core_models
from src.services.customer_debt import debt_breakdown
from src.services.daily_summary import format_sum


class Command(BaseCommand):
    help = ("Read-only: runs debt_breakdown() for every customer and reports how many have an unexplained "
            "'avvalgi qarz' (legacy != 0), their sum and the largest one. Names, phones and amounts per customer "
            "are not printed; only customer ids. Changes nothing.")

    def add_arguments(self, parser):
        parser.add_argument("--ids", action="store_true", help="Also list the ids of customers with legacy != 0.")

    def handle(self, *args, ids=False, **options):
        customers = list(core_models.Customer.objects.order_by("id").values_list("id", flat=True))
        legacy_ids, legacy_sum, largest, largest_id, broken = [], Decimal("0"), Decimal("0"), None, 0
        for customer_id in customers:
            b = debt_breakdown(customer_id)
            if b.from_purchases + b.additional != b.total:
                broken += 1  # never expected: the parts are defined to add up
            if b.legacy != 0:
                legacy_ids.append(customer_id)
                legacy_sum += b.legacy
                if abs(b.legacy) > abs(largest):
                    largest, largest_id = b.legacy, customer_id
        self.stdout.write(f"Haridorlar: {len(customers)}")
        self.stdout.write(f"Qismlar jami qarzga teng emas: {broken}")
        self.stdout.write(f"Avvalgi qarzi bor (legacy != 0): {len(legacy_ids)}")
        self.stdout.write(f"Avvalgi qarz yig'indisi: {format_sum(legacy_sum)} so'm")
        if largest_id is not None:
            self.stdout.write(f"Eng katta farq: {format_sum(largest)} so'm (haridor #{largest_id})")
        if ids and legacy_ids:
            self.stdout.write("Id'lar: " + ", ".join(str(i) for i in legacy_ids))
