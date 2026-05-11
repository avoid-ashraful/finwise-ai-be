import pytest
from django.core.management import call_command

from apps.catalog.models import Bank, CreditCard
from apps.core.enums import CardStatusChoices, NetworkChoices


@pytest.mark.django_db
class TestSeedInitialCatalogCommand:
    def test_seed_initial_catalog_creates_banks_and_cards(self):
        call_command("seed_initial_catalog")

        assert Bank.objects.filter(slug="ebl").exists()
        card = CreditCard.objects.get(slug="ebl-visa-signature")
        assert card.bank.slug == "ebl"
        assert card.network == NetworkChoices.VISA
        assert card.status == CardStatusChoices.DRAFT

    def test_seed_initial_catalog_is_idempotent(self):
        call_command("seed_initial_catalog")
        call_command("seed_initial_catalog")

        assert Bank.objects.count() == 3
        assert CreditCard.objects.count() == 4
