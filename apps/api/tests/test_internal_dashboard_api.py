from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.catalog.factories import BankFactory
from apps.catalog.models import CreditCard, OfferVariant
from apps.core.enums import (
    CardStatusChoices,
    CrawlRunStatusChoices,
    CrawlTriggerChoices,
    ExtractedFactStatusChoices,
    ExtractionRunStatusChoices,
    FieldDataTypeChoices,
    NetworkChoices,
    OfferVariantStatusChoices,
    ReviewTaskStatusChoices,
)
from apps.crawl.models import CrawlRun
from apps.extraction.models import (
    ExtractedFact,
    ExtractionPrompt,
    ExtractionRun,
    FieldSchema,
    ReviewTask,
)
from apps.sources.factories import SourceDocumentFactory


@pytest.mark.django_db
class TestInternalDashboardAPI:
    def test_dashboard_summary_returns_pipeline_counts(self, authed_api_client):
        user = UserFactory()
        bank = BankFactory()
        card = CreditCard.objects.create(
            bank=bank,
            display_name="EBL Visa Signature",
            slug="ebl-visa-signature",
            network=NetworkChoices.VISA,
            tier="SIGNATURE",
            status=CardStatusChoices.DRAFT,
        )
        document = SourceDocumentFactory(bank=bank)
        prompt = ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="extract facts",
        )
        run = ExtractionRun.objects.create(
            source_document=document,
            prompt=prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        schema = FieldSchema.objects.create(
            field_path="fees.annual",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Annual fee",
        )
        ExtractedFact.objects.create(
            extraction_run=run,
            source_document=document,
            field_schema=schema,
            value_text="1000",
            value_normalized={"amount": "1000.00", "currency": "BDT"},
            status=ExtractedFactStatusChoices.PENDING,
        )
        ReviewTask.objects.create(
            card=card,
            source_document=document,
            status=ReviewTaskStatusChoices.OPEN,
            opened_at=timezone.now(),
            summary={"pending_fields": ["fees.annual"]},
        )
        OfferVariant.objects.create(
            card=card,
            version=1,
            status=OfferVariantStatusChoices.PUBLISHED,
            effective_from=timezone.now().date(),
            primary_source_document=document,
            published_at=timezone.now(),
            published_by=user,
        )
        latest_run = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.MANUAL,
            status=CrawlRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
            triggered_by=user,
            stats_json={"failed": 0, "queued": 0, "skipped_unchanged": 0, "succeeded": 1},
        )
        client = authed_api_client(user)

        response = client.get("/api/v1/internal/dashboard/")

        assert response.status_code == 200
        assert response.json() == {
            "source_documents_total": 1,
            "extraction_runs_running": 1,
            "review_tasks_open": 1,
            "pending_facts": 1,
            "published_variants": 1,
            "latest_crawl_run": {
                "id": str(latest_run.id),
                "status": CrawlRunStatusChoices.SUCCEEDED,
            },
        }


@pytest.mark.django_db
class TestInternalCardAuditAPI:
    def test_card_audit_returns_documents_runs_tasks_and_variants(self, authed_api_client):
        user = UserFactory()
        bank = BankFactory()
        card = CreditCard.objects.create(
            bank=bank,
            display_name="EBL Visa Signature",
            slug="ebl-visa-signature",
            network=NetworkChoices.VISA,
            tier="SIGNATURE",
            status=CardStatusChoices.DRAFT,
        )
        document = SourceDocumentFactory(bank=bank)
        prompt = ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="extract facts",
        )
        run = ExtractionRun.objects.create(
            source_document=document,
            prompt=prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )
        schema = FieldSchema.objects.create(
            field_path="fees.annual",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Annual fee",
        )
        fact = ExtractedFact.objects.create(
            extraction_run=run,
            source_document=document,
            field_schema=schema,
            value_text="1000",
            value_normalized={"amount": "1000.00", "currency": "BDT"},
            confidence=Decimal("0.9800"),
            status=ExtractedFactStatusChoices.APPROVED,
        )
        task = ReviewTask.objects.create(
            card=card,
            source_document=document,
            status=ReviewTaskStatusChoices.DONE,
            opened_at=timezone.now(),
            closed_at=timezone.now(),
            summary={"pending_fields": ["fees.annual"]},
        )
        variant = OfferVariant.objects.create(
            card=card,
            version=1,
            status=OfferVariantStatusChoices.PUBLISHED,
            effective_from=timezone.now().date(),
            primary_source_document=document,
            published_at=timezone.now(),
            published_by=user,
        )
        fact.applied_to_offer_variant = variant
        fact.save(update_fields=["applied_to_offer_variant", "updated_at"])
        client = authed_api_client(user)

        response = client.get(f"/api/v1/internal/cards/{card.id}/audit/")

        assert response.status_code == 200
        payload = response.json()
        assert payload["card"]["id"] == str(card.id)
        assert payload["source_documents"][0]["id"] == str(document.id)
        assert payload["extraction_runs"][0]["id"] == str(run.id)
        assert payload["review_tasks"][0]["id"] == str(task.id)
        assert payload["variants"][0]["id"] == str(variant.id)
