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
    ReviewTaskStatusChoices,
)
from apps.extraction.models import (
    ExtractedFact,
    ExtractionPrompt,
    ExtractionRun,
    FieldSchema,
    ReviewTask,
)
from apps.extraction.services.review_queue import build_review_tasks
from apps.sources.factories import SourceDocumentFactory


@pytest.mark.django_db
class TestBuildReviewTasks:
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

    def _create_fact(self, *, field_path: str, status: str):
        schema, _ = FieldSchema.objects.get_or_create(
            field_path=field_path,
            defaults={
                "data_type": FieldDataTypeChoices.STRING,
                "validator_key": "",
                "description": field_path,
            },
        )
        return ExtractedFact.objects.create(
            extraction_run=self.run,
            source_document=self.document,
            field_schema=schema,
            value_text="raw",
            value_normalized={"value": "normalized"},
            status=status,
        )

    def test_creates_open_review_task_for_pending_facts(self):
        self._create_fact(field_path="fees.annual", status=ExtractedFactStatusChoices.PENDING)
        self._create_fact(field_path="benefits.lounge", status=ExtractedFactStatusChoices.PENDING)

        tasks = build_review_tasks(card_id=self.card.id, document_id=self.document.id)

        assert len(tasks) == 1
        task = tasks[0]
        assert task.card == self.card
        assert task.source_document == self.document
        assert task.status == ReviewTaskStatusChoices.OPEN
        assert task.summary == "Review 2 pending facts: benefits.lounge, fees.annual"
        assert ReviewTask.objects.count() == 1

    def test_returns_existing_open_task_instead_of_creating_duplicate(self):
        self._create_fact(field_path="fees.annual", status=ExtractedFactStatusChoices.PENDING)
        existing_task = ReviewTask.objects.create(
            card=self.card,
            source_document=self.document,
            status=ReviewTaskStatusChoices.OPEN,
            summary="Existing task",
            opened_at=timezone.now(),
        )

        tasks = build_review_tasks(card_id=self.card.id, document_id=self.document.id)

        assert tasks == [existing_task]
        assert ReviewTask.objects.count() == 1

    def test_returns_no_tasks_when_document_has_no_pending_facts(self):
        self._create_fact(field_path="fees.annual", status=ExtractedFactStatusChoices.AUTO_APPROVED)

        tasks = build_review_tasks(card_id=self.card.id, document_id=self.document.id)

        assert tasks == []
        assert ReviewTask.objects.count() == 0

    def test_ignores_non_pending_facts_when_building_summary(self):
        self._create_fact(field_path="fees.annual", status=ExtractedFactStatusChoices.PENDING)
        self._create_fact(field_path="fees.late", status=ExtractedFactStatusChoices.REJECTED)

        tasks = build_review_tasks(card_id=self.card.id, document_id=self.document.id)

        assert len(tasks) == 1
        assert tasks[0].summary == "Review 1 pending facts: fees.annual"
