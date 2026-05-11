import pytest
from django.utils import timezone

from apps.catalog.factories import BankFactory
from apps.catalog.models import CreditCard, Fee, OfferVariant
from apps.core.enums import (
    CardStatusChoices,
    FeeFrequencyChoices,
    FeeKindChoices,
    NetworkChoices,
    OfferVariantStatusChoices,
)
from apps.sources.factories import SourceDocumentFactory


@pytest.mark.django_db
class TestPublicMetadataAPI:
    def _create_card(self, *, bank, slug, display_name):
        return CreditCard.objects.create(
            bank=bank,
            slug=slug,
            display_name=display_name,
            network=NetworkChoices.VISA,
            tier="PLATINUM",
            status=CardStatusChoices.PUBLISHED,
        )

    def test_banks_list_returns_only_active_banks_with_published_card_counts(self, api_client):
        active_bank = BankFactory(slug="ebl", name="Eastern Bank PLC", is_active=True)
        inactive_bank = BankFactory(slug="legacy", name="Legacy Bank", is_active=False)
        self._create_card(bank=active_bank, slug="ebl-1", display_name="EBL One")
        self._create_card(bank=active_bank, slug="ebl-2", display_name="EBL Two")
        self._create_card(bank=inactive_bank, slug="legacy-1", display_name="Legacy One")

        response = api_client.get("/api/v1/banks/")

        assert response.status_code == 200
        assert response.json()["results"] == [
            {
                "slug": "ebl",
                "name": "Eastern Bank PLC",
                "official_url": active_bank.official_url,
                "card_count": 2,
            }
        ]

    def test_compare_returns_requested_cards_with_published_facts(self, api_client):
        from apps.api.tests.test_public_cards_api import TestPublicCardsAPI

        helper = TestPublicCardsAPI()
        bank = BankFactory(slug="ebl")
        card_one = helper._create_card(bank=bank, slug="ebl-one", display_name="EBL One")
        card_two = helper._create_card(bank=bank, slug="ebl-two", display_name="EBL Two")
        helper._create_fact(card=card_one, field_path="fees.annual", value_text="Annual fee BDT 1000")
        helper._create_fact(card=card_two, field_path="fees.annual", value_text="Annual fee BDT 2000")

        response = api_client.get("/api/v1/compare/?cards=ebl-one,ebl-two")

        assert response.status_code == 200
        payload = response.json()
        assert [card["slug"] for card in payload["cards"]] == ["ebl-one", "ebl-two"]
        assert payload["cards"][0]["facts"][0]["field"]["path"] == "fees.annual"

    def test_card_sources_returns_unique_approved_fact_documents(self, api_client):
        from apps.api.tests.test_public_cards_api import TestPublicCardsAPI

        helper = TestPublicCardsAPI()
        bank = BankFactory(slug="ebl")
        card = helper._create_card(bank=bank, slug="ebl-one", display_name="EBL One")
        fact, _ = helper._create_fact(card=card, field_path="fees.annual")

        response = api_client.get(f"/api/v1/cards/{card.slug}/sources/")

        assert response.status_code == 200
        assert response.json()["sources"] == [
            {
                "document_id": str(fact.source_document_id),
                "url": fact.source_document.url,
                "retrieved_at": fact.source_document.fetched_at.isoformat().replace("+00:00", "Z"),
                "fact_paths": ["fees.annual"],
            }
        ]

    def test_card_history_returns_published_variant_timeline(self, api_client):
        bank = BankFactory(slug="ebl")
        card = self._create_card(bank=bank, slug="ebl-one", display_name="EBL One")
        older_doc = SourceDocumentFactory(bank=bank)
        latest_doc = SourceDocumentFactory(bank=bank)
        older_variant = OfferVariant.objects.create(
            card=card,
            version=1,
            status=OfferVariantStatusChoices.SUPERSEDED,
            effective_from=timezone.now().date(),
            primary_source_document=older_doc,
            published_at=timezone.now(),
        )
        latest_variant = OfferVariant.objects.create(
            card=card,
            version=2,
            status=OfferVariantStatusChoices.PUBLISHED,
            effective_from=timezone.now().date(),
            primary_source_document=latest_doc,
            published_at=timezone.now(),
            supersedes=older_variant,
        )
        Fee.objects.create(
            offer_variant=latest_variant,
            kind=FeeKindChoices.ANNUAL,
            amount_min="5000.00",
            amount_max="5000.00",
            currency="BDT",
            frequency=FeeFrequencyChoices.PER_YEAR,
            source_document=latest_doc,
            source_locator="p.1",
        )

        response = api_client.get(f"/api/v1/cards/{card.slug}/history/")

        assert response.status_code == 200
        payload = response.json()
        assert [item["version"] for item in payload["history"]] == [2, 1]
        assert payload["history"][0]["source_document"]["url"] == latest_doc.url
        assert payload["history"][0]["fee_count"] == 1

    def test_report_issue_creates_data_issue_record(self, api_client):
        bank = BankFactory(slug="ebl")
        card = self._create_card(bank=bank, slug="ebl-one", display_name="EBL One")

        response = api_client.post(
            "/api/v1/data-issues/",
            {
                "card_slug": card.slug,
                "field_path": "fees.annual",
                "source_url": "https://bank.example.com/schedule.pdf",
                "detail": "Annual fee appears outdated on the card page.",
                "reporter_email": "reader@example.com",
            },
            format="json",
        )

        assert response.status_code == 201
        assert response.json()["status"] == "OPEN"
        assert response.json()["card_slug"] == card.slug
