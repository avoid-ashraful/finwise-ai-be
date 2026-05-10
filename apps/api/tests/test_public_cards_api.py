import pytest
from django.utils import timezone

from apps.catalog.factories import BankFactory
from apps.catalog.models import CreditCard
from apps.core.enums import (
    CardStatusChoices,
    ExtractedFactStatusChoices,
    ExtractionRunStatusChoices,
    FieldDataTypeChoices,
    NetworkChoices,
    ReviewDecisionChoices,
)
from apps.extraction.models import (
    ExtractedFact,
    ExtractionPrompt,
    ExtractionRun,
    FieldSchema,
    ReviewDecision,
    ReviewTask,
)
from apps.sources.factories import SourceDocumentFactory


@pytest.mark.django_db
class TestPublicCardsAPI:
    list_url = "/api/v1/cards/"

    def _create_card(
        self,
        *,
        bank=None,
        slug="visa-platinum",
        display_name="Visa Platinum",
        status=CardStatusChoices.PUBLISHED,
    ):
        bank = bank or BankFactory()
        return CreditCard.objects.create(
            bank=bank,
            slug=slug,
            display_name=display_name,
            network=NetworkChoices.VISA,
            tier="PLATINUM",
            status=status,
        )

    def _create_fact(
        self,
        *,
        card,
        field_path="fees.annual",
        decision=ReviewDecisionChoices.APPROVE,
        fact_status=ExtractedFactStatusChoices.APPROVED,
        value_text="Annual fee BDT 5000",
        value_normalized=None,
        page_no=2,
        fetched_at=None,
    ):
        fetched_at = fetched_at or timezone.now()
        document = SourceDocumentFactory(
            bank=card.bank,
            fetched_at=fetched_at,
            last_seen_at=fetched_at,
        )
        prompt, _ = ExtractionPrompt.objects.get_or_create(
            key="card-facts",
            version=1,
            defaults={
                "model_id": "claude-4",
                "body": "extract fields",
            },
        )
        run = ExtractionRun.objects.create(
            source_document=document,
            prompt=prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.SUCCEEDED,
            started_at=fetched_at,
            finished_at=fetched_at,
        )
        schema, _ = FieldSchema.objects.get_or_create(
            field_path=field_path,
            defaults={
                "data_type": FieldDataTypeChoices.JSON,
                "validator_key": "json",
                "description": "Annual fee",
            },
        )
        fact = ExtractedFact.objects.create(
            extraction_run=run,
            source_document=document,
            field_schema=schema,
            page_no=page_no,
            bbox_json={"x": 1, "y": 2, "w": 3, "h": 4},
            value_text=value_text,
            value_normalized=value_normalized or {"amount": "5000.00", "currency": "BDT"},
            confidence="0.9800",
            status=fact_status,
        )
        task = ReviewTask.objects.create(
            card=card,
            source_document=document,
            opened_at=fetched_at,
        )
        ReviewDecision.objects.create(
            task=task,
            extracted_fact=fact,
            decision=decision,
        )
        return fact, task

    def test_list_returns_only_published_cards(self, api_client):
        published_card = self._create_card(
            slug="published-card",
            display_name="Published Card",
        )
        self._create_card(
            slug="draft-card",
            display_name="Draft Card",
            status=CardStatusChoices.DRAFT,
        )

        response = api_client.get(self.list_url)

        assert response.status_code == 200
        payload = response.json()
        assert payload["count"] == 1
        assert payload["results"] == [
            {
                "slug": published_card.slug,
                "name": published_card.display_name,
                "bank": {
                    "slug": published_card.bank.slug,
                    "name": published_card.bank.name,
                },
                "updated_at": published_card.updated_at.isoformat().replace("+00:00", "Z"),
            }
        ]

    def test_list_returns_paginated_shape(self, api_client):
        self._create_card(slug="card-1", display_name="Card 1")
        self._create_card(slug="card-2", display_name="Card 2")

        response = api_client.get(self.list_url)

        assert response.status_code == 200
        payload = response.json()
        assert payload["count"] == 2
        assert payload["next"] is None
        assert payload["previous"] is None
        assert len(payload["results"]) == 2

    def test_detail_returns_404_for_unknown_slug(self, api_client):
        response = api_client.get("/api/v1/cards/missing-card/")

        assert response.status_code == 404

    def test_detail_returns_only_approved_facts_with_source_citations(self, api_client):
        card = self._create_card()
        approved_fact, _ = self._create_fact(card=card, field_path="fees.annual")
        self._create_fact(
            card=card,
            field_path="fees.joining",
            decision=ReviewDecisionChoices.REJECT,
            fact_status=ExtractedFactStatusChoices.REJECTED,
            value_text="Joining fee BDT 3000",
            value_normalized={"amount": "3000.00", "currency": "BDT"},
        )

        response = api_client.get(f"/api/v1/cards/{card.slug}/")

        assert response.status_code == 200
        payload = response.json()
        assert payload["slug"] == card.slug
        assert payload["name"] == card.display_name
        assert payload["bank"] == {"slug": card.bank.slug, "name": card.bank.name}
        assert payload["facts"] == [
            {
                "field": {
                    "path": approved_fact.field_schema.field_path,
                    "label": approved_fact.field_schema.description,
                    "data_type": approved_fact.field_schema.data_type,
                },
                "value": approved_fact.value_normalized,
                "value_text": approved_fact.value_text,
                "confidence": "0.9800",
                "source": {
                    "document_id": str(approved_fact.source_document_id),
                    "url": approved_fact.source_document.url,
                    "retrieved_at": (
                        approved_fact.source_document.fetched_at.isoformat().replace(
                            "+00:00",
                            "Z",
                        )
                    ),
                    "locator": {
                        "page": approved_fact.page_no,
                        "bbox": approved_fact.bbox_json,
                    },
                },
                "review": {
                    "decision": ReviewDecisionChoices.APPROVE,
                },
            }
        ]

    def test_detail_uses_latest_review_decision_for_fact_visibility(self, api_client):
        card = self._create_card()
        fact, task = self._create_fact(card=card, field_path="fees.annual")
        ReviewDecision.objects.create(
            task=task,
            extracted_fact=fact,
            decision=ReviewDecisionChoices.REJECT,
        )

        response = api_client.get(f"/api/v1/cards/{card.slug}/")

        assert response.status_code == 200
        assert response.json()["facts"] == []

    def test_detail_keeps_query_count_bounded(self, api_client, django_assert_num_queries):
        card = self._create_card()
        self._create_fact(card=card, field_path="fees.annual")
        self._create_fact(
            card=card,
            field_path="rewards.cashback",
            value_text="Cashback 5%",
            value_normalized={"percentage": "5.00"},
        )

        with django_assert_num_queries(2):
            response = api_client.get(f"/api/v1/cards/{card.slug}/")

        assert response.status_code == 200
        assert len(response.json()["facts"]) == 2
