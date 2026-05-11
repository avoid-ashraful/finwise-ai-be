from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog.models import Bank, CreditCard
from apps.catalog.seed_data import DEFAULT_CARD_FIELDS, INITIAL_BANKS


class Command(BaseCommand):
    help = "Seed the initial manual bank and card catalog."

    @transaction.atomic
    def handle(self, *args, **options):
        created_banks = 0
        created_cards = 0

        for bank_payload in INITIAL_BANKS:
            bank, bank_created = Bank.objects.update_or_create(
                slug=bank_payload["slug"],
                defaults={
                    "name": bank_payload["name"],
                    "official_url": bank_payload["official_url"],
                    "is_active": True,
                },
            )
            if bank_created:
                created_banks += 1

            for card_payload in bank_payload["cards"]:
                _, card_created = CreditCard.objects.update_or_create(
                    bank=bank,
                    slug=card_payload["slug"],
                    defaults={
                        **DEFAULT_CARD_FIELDS,
                        "display_name": card_payload["display_name"],
                        "network": card_payload["network"],
                        "tier": card_payload["tier"],
                    },
                )
                if card_created:
                    created_cards += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded initial catalog: {created_banks} bank(s) created, {created_cards} card(s) created."
            )
        )
