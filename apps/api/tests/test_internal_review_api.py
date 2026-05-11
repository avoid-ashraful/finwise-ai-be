from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.catalog.factories import BankFactory
from apps.catalog.models import (
    Benefit,
    CreditCard,
    EligibilityRule,
    Fee,
    InterestRate,
    LoungeAccessRule,
    OfferVariant,
    RewardScheme,
)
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

    def test_submit_edit_decision_requires_final_value(self, authed_api_client):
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
            },
            format="json",
        )

        assert response.status_code == 400
        assert response.json() == {
            "final_value_normalized": ["This field is required when decision is EDIT."]
        }

    def test_submit_review_decision_rejects_fact_from_another_document(self, authed_api_client):
        self._create_fact(field_path="fees.annual")
        other_document = SourceDocumentFactory(bank=self.bank)
        other_run = ExtractionRun.objects.create(
            source_document=other_document,
            prompt=self.prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )
        schema = FieldSchema.objects.get(field_path="fees.annual")
        foreign_fact = ExtractedFact.objects.create(
            extraction_run=other_run,
            source_document=other_document,
            field_schema=schema,
            page_no=1,
            bbox_json={},
            value_text="Annual fee BDT 7000",
            value_normalized={"value": "7000.00", "currency": "BDT"},
            confidence=Decimal("0.9800"),
            status=ExtractedFactStatusChoices.PENDING,
        )
        local_fact = self._create_fact(field_path="fees.annual")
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
                "fact_id": str(foreign_fact.id),
                "decision": ReviewDecisionChoices.APPROVE,
            },
            format="json",
        )

        assert response.status_code == 404
        local_fact.refresh_from_db()
        assert local_fact.status == ExtractedFactStatusChoices.PENDING
        assert ReviewDecision.objects.filter(task=task).count() == 0


@pytest.mark.django_db
class TestInternalVariantAPI:
    def setup_method(self):
        self.bank = BankFactory()
        self.card = CreditCard.objects.create(
            bank=self.bank,
            slug="mastercard-world",
            display_name="Mastercard World",
            network=NetworkChoices.MASTERCARD,
            tier="WORLD",
            status=CardStatusChoices.PUBLISHED,
        )
        self.document = SourceDocumentFactory(bank=self.bank)
        self.reviewer = UserFactory()

    def _create_variant(
        self,
        *,
        version,
        annual_fee,
        status=OfferVariantStatusChoices.PUBLISHED,
        supersedes=None,
    ):
        variant = OfferVariant.objects.create(
            card=self.card,
            version=version,
            status=status,
            effective_from=timezone.now().date(),
            supersedes=supersedes,
            primary_source_document=self.document,
            published_at=timezone.now(),
            published_by=self.reviewer,
        )
        Fee.objects.create(
            offer_variant=variant,
            kind="ANNUAL",
            amount_min=Decimal(annual_fee),
            currency="BDT",
            frequency="PER_YEAR",
            source_document=self.document,
            source_locator="page=2",
        )
        RewardScheme.objects.create(
            offer_variant=variant,
            kind="CASHBACK",
            base_earn_rate=Decimal("5.0000"),
            earn_unit="% per spend",
            source_document=self.document,
            source_locator="page=3",
        )
        EligibilityRule.objects.create(
            offer_variant=variant,
            applicant_type="SALARIED",
            min_monthly_income_bdt=Decimal("60000.00"),
            source_document=self.document,
            source_locator="page=4",
        )
        LoungeAccessRule.objects.create(
            offer_variant=variant,
            program_name="Priority Pass",
            geography_scope="INTERNATIONAL",
            visit_count=4,
            visit_period="PER_QUARTER",
            source_document=self.document,
            source_locator="page=5",
        )
        InterestRate.objects.create(
            offer_variant=variant,
            kind="PURCHASE",
            apr_yearly_pct=Decimal("36.0000"),
            source_document=self.document,
            source_locator="page=6",
        )
        Benefit.objects.create(
            offer_variant=variant,
            kind="CONCIERGE",
            title="24/7 Concierge",
            description="Travel and dining assistance",
            partner="Visa",
            source_document=self.document,
            source_locator="page=7",
        )
        return variant

    def test_list_variants_returns_card_variants_newest_first(self, authed_api_client):
        older = self._create_variant(
            version=1,
            annual_fee="3000.00",
            status=OfferVariantStatusChoices.SUPERSEDED,
        )
        newer = self._create_variant(
            version=2,
            annual_fee="5000.00",
            supersedes=older,
        )
        client = authed_api_client(self.reviewer)

        response = client.get(f"/api/v1/internal/cards/{self.card.id}/variants/")

        assert response.status_code == 200
        assert response.json() == {
            "count": 2,
            "next": None,
            "previous": None,
            "results": [
                {
                    "id": str(newer.id),
                    "version": 2,
                    "status": OfferVariantStatusChoices.PUBLISHED,
                    "effective_from": newer.effective_from.isoformat(),
                    "published_at": newer.published_at.isoformat().replace("+00:00", "Z"),
                    "fee_count": 1,
                },
                {
                    "id": str(older.id),
                    "version": 1,
                    "status": OfferVariantStatusChoices.SUPERSEDED,
                    "effective_from": older.effective_from.isoformat(),
                    "published_at": older.published_at.isoformat().replace("+00:00", "Z"),
                    "fee_count": 1,
                },
            ],
        }

    def test_variant_detail_returns_fee_rows_and_primary_source(self, authed_api_client):
        variant = self._create_variant(version=1, annual_fee="4500.00")
        client = authed_api_client(self.reviewer)

        response = client.get(f"/api/v1/internal/cards/{self.card.id}/variants/{variant.id}/")

        assert response.status_code == 200
        assert response.json() == {
            "id": str(variant.id),
            "version": 1,
            "status": OfferVariantStatusChoices.PUBLISHED,
            "effective_from": variant.effective_from.isoformat(),
            "published_at": variant.published_at.isoformat().replace("+00:00", "Z"),
            "primary_source_document": {
                "id": str(self.document.id),
                "url": self.document.url,
            },
            "fees": [
                {
                    "kind": "ANNUAL",
                    "amount_min": "4500.00",
                    "amount_max": None,
                    "currency": "BDT",
                    "frequency": "PER_YEAR",
                    "source_locator": "page=2",
                }
            ],
            "reward_schemes": [
                {
                    "kind": "CASHBACK",
                    "base_earn_rate": "5.0000",
                    "earn_unit": "% per spend",
                    "points_value_bdt": None,
                    "monthly_cap": None,
                    "expiry_months": None,
                    "source_locator": "page=3",
                }
            ],
            "eligibility_rules": [
                {
                    "applicant_type": "SALARIED",
                    "min_monthly_income_bdt": "60000.00",
                    "min_age": None,
                    "max_age": None,
                    "residency_requirement": "",
                    "employment_requirement": "",
                    "documents_required": [],
                    "source_locator": "page=4",
                }
            ],
            "lounge_rules": [
                {
                    "program_name": "Priority Pass",
                    "geography_scope": "INTERNATIONAL",
                    "visit_count": 4,
                    "visit_period": "PER_QUARTER",
                    "guest_policy": "",
                    "activation_type": "",
                    "activation_threshold_amount": None,
                    "fee_after_limit": None,
                    "currency": "BDT",
                    "source_locator": "page=5",
                }
            ],
            "interest_rates": [
                {
                    "kind": "PURCHASE",
                    "apr_monthly_pct": None,
                    "apr_yearly_pct": "36.0000",
                    "min_pct": None,
                    "max_pct": None,
                    "source_locator": "page=6",
                }
            ],
            "benefits": [
                {
                    "kind": "CONCIERGE",
                    "title": "24/7 Concierge",
                    "description": "Travel and dining assistance",
                    "partner": "Visa",
                    "valid_until": None,
                    "terms_url": "",
                    "source_locator": "page=7",
                }
            ],
        }
