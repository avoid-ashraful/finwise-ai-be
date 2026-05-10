from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.catalog.factories import BankFactory
from apps.catalog.models import CreditCard, Fee, OfferVariant
from apps.core.enums import (
    CardStatusChoices,
    ExtractedFactStatusChoices,
    ExtractionRunStatusChoices,
    FieldDataTypeChoices,
    NetworkChoices,
    OfferVariantStatusChoices,
    ReviewDecisionChoices,
    ReviewTaskStatusChoices,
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
class TestInternalReviewAPI:
    def setup_method(self):
        self.bank = BankFactory()
        self.card = CreditCard.objects.create(
            bank=self.bank,
            slug="visa-platinum",
            display_name="Visa Platinum",
            network=NetworkChoices.VISA,
            tier="PLATINUM",
            status=CardStatusChoices.PUBLISHED,
        )
        self.document = SourceDocumentFactory(bank=self.bank)
        self.prompt = ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="extract facts",
        )
        self.run = ExtractionRun.objects.create(
            source_document=self.document,
            prompt=self.prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )
        self.reviewer = UserFactory()

    def _create_fact(
        self,
        *,
        field_path,
        status=ExtractedFactStatusChoices.PENDING,
        value_text="Annual fee BDT 5000",
        value_normalized=None,
    ):
        schema, _ = FieldSchema.objects.get_or_create(
            field_path=field_path,
            defaults={
                "data_type": FieldDataTypeChoices.JSON,
                "validator_key": "",
                "description": field_path,
            },
        )
        return ExtractedFact.objects.create(
            extraction_run=self.run,
            source_document=self.document,
            field_schema=schema,
            page_no=2,
            bbox_json={"x": 1, "y": 2, "w": 3, "h": 4},
            value_text=value_text,
            value_normalized=value_normalized or {"value": "5000.00", "currency": "BDT"},
            confidence=Decimal("0.9800"),
            status=status,
        )

    def test_internal_endpoints_require_authentication(self, api_client):
        response = api_client.get("/api/v1/internal/review-tasks/")

        assert response.status_code == 403

    def test_create_review_task_builds_task_for_pending_document_facts(self, authed_api_client):
        self._create_fact(field_path="fees.annual")
        self._create_fact(field_path="fees.joining")
        client = authed_api_client(self.reviewer)

        response = client.post(
            f"/api/v1/internal/cards/{self.card.id}/review-tasks/",
            {"document_id": str(self.document.id)},
            format="json",
        )

        assert response.status_code == 201
        payload = response.json()
        assert len(payload["tasks"]) == 1
        task = ReviewTask.objects.get(id=payload["tasks"][0]["id"])
        assert payload == {
            "tasks": [
                {
                    "id": str(task.id),
                    "status": ReviewTaskStatusChoices.OPEN,
                    "summary": "Review 2 pending facts: fees.annual, fees.joining",
                }
            ]
        }

    def test_list_review_tasks_returns_open_tasks_with_pending_facts(self, authed_api_client):
        fact = self._create_fact(field_path="fees.annual")
        task = ReviewTask.objects.create(
            card=self.card,
            source_document=self.document,
            status=ReviewTaskStatusChoices.OPEN,
            summary="Review 1 pending facts: fees.annual",
            opened_at=timezone.now(),
        )
        client = authed_api_client(self.reviewer)

        response = client.get("/api/v1/internal/review-tasks/")

        assert response.status_code == 200
        assert response.json() == {
            "count": 1,
            "next": None,
            "previous": None,
            "results": [
                {
                    "id": str(task.id),
                    "card": {
                        "id": str(self.card.id),
                        "slug": self.card.slug,
                        "name": self.card.display_name,
                    },
                    "document_id": str(self.document.id),
                    "status": ReviewTaskStatusChoices.OPEN,
                    "summary": task.summary,
                    "facts": [
                        {
                            "id": str(fact.id),
                            "field_path": "fees.annual",
                            "value": fact.value_normalized,
                            "value_text": fact.value_text,
                            "status": ExtractedFactStatusChoices.PENDING,
                        }
                    ],
                }
            ],
        }

    def test_submit_review_decision_approves_fact_and_closes_task(self, authed_api_client):
        fact = self._create_fact(field_path="fees.annual")
        task = ReviewTask.objects.create(
            card=self.card,
            source_document=self.document,
            status=ReviewTaskStatusChoices.OPEN,
            summary="Review 1 pending facts: fees.annual",
            opened_at=timezone.now(),
        )
        client = authed_api_client(self.reviewer)

        response = client.post(
            f"/api/v1/internal/review-tasks/{task.id}/decisions/",
            {
                "fact_id": str(fact.id),
                "decision": ReviewDecisionChoices.APPROVE,
                "reviewer_notes": "Verified against tariff PDF",
            },
            format="json",
        )

        assert response.status_code == 201
        fact.refresh_from_db()
        task.refresh_from_db()
        decision = ReviewDecision.objects.get(task=task, extracted_fact=fact)
        assert decision.decision == ReviewDecisionChoices.APPROVE
        assert fact.status == ExtractedFactStatusChoices.APPROVED
        assert fact.reviewer == self.reviewer
        assert fact.reviewer_notes == "Verified against tariff PDF"
        assert task.status == ReviewTaskStatusChoices.DONE
        assert task.closed_at is not None
        assert response.json() == {
            "decision_id": str(decision.id),
            "fact_status": ExtractedFactStatusChoices.APPROVED,
            "task_status": ReviewTaskStatusChoices.DONE,
        }

    def test_submit_edit_decision_updates_normalized_value(self, authed_api_client):
        fact = self._create_fact(field_path="fees.annual")
        task = ReviewTask.objects.create(
            card=self.card,
            source_document=self.document,
            status=ReviewTaskStatusChoices.OPEN,
            summary="Review 1 pending facts: fees.annual",
            opened_at=timezone.now(),
        )
        client = authed_api_client(self.reviewer)

        response = client.post(
            f"/api/v1/internal/review-tasks/{task.id}/decisions/",
            {
                "fact_id": str(fact.id),
                "decision": ReviewDecisionChoices.EDIT,
                "final_value_normalized": {"value": "4500.00", "currency": "BDT"},
            },
            format="json",
        )

        assert response.status_code == 201
        fact.refresh_from_db()
        assert fact.status == ExtractedFactStatusChoices.APPROVED
        assert fact.value_normalized == {"value": "4500.00", "currency": "BDT"}
        assert response.json()["fact_status"] == ExtractedFactStatusChoices.APPROVED

    def test_publish_endpoint_creates_variant_from_approved_facts(self, authed_api_client):
        annual_fact = self._create_fact(
            field_path="fees.annual",
            status=ExtractedFactStatusChoices.APPROVED,
        )
        joining_fact = self._create_fact(
            field_path="fees.joining",
            status=ExtractedFactStatusChoices.APPROVED,
            value_normalized={"value": "1000.00", "currency": "BDT"},
        )
        client = authed_api_client(self.reviewer)

        response = client.post(
            f"/api/v1/internal/cards/{self.card.id}/publish/",
            {"fact_ids": [str(annual_fact.id), str(joining_fact.id)]},
            format="json",
        )

        assert response.status_code == 201
        variant = OfferVariant.objects.get(id=response.json()["variant_id"])
        assert response.json() == {
            "variant_id": str(variant.id),
            "version": 1,
            "status": OfferVariantStatusChoices.PUBLISHED,
            "fee_count": 2,
        }
        assert Fee.objects.filter(offer_variant=variant).count() == 2
