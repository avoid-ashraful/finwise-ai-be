from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.catalog.factories import BankFactory
from apps.core.enums import (
    ExtractedFactStatusChoices,
    ExtractionRunStatusChoices,
    FieldDataTypeChoices,
)
from apps.extraction.models import ExtractedFact, ExtractionPrompt, ExtractionRun, FieldSchema
from apps.extraction.services.fact_persistence import persist_extracted_fact
from apps.sources.factories import SourceDocumentFactory


@pytest.mark.django_db
class TestPersistExtractedFact:
    def setup_method(self):
        self.bank = BankFactory()
        self.source_document = SourceDocumentFactory(bank=self.bank)
        self.prompt = ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="extract facts",
        )
        self.run = ExtractionRun.objects.create(
            source_document=self.source_document,
            prompt=self.prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )

    def test_persists_normalized_decimal_fact_and_auto_approves_low_risk(self):
        FieldSchema.objects.create(
            field_path="fees.annual",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Annual fee",
        )

        fact = persist_extracted_fact(
            run=self.run,
            field_path="fees.annual",
            raw_value="1,234.50",
            page_no=3,
            bbox={"x": 1, "y": 2, "w": 3, "h": 4},
            confidence=Decimal("0.9800"),
        )

        assert fact.extraction_run == self.run
        assert fact.source_document == self.source_document
        assert fact.field_schema.field_path == "fees.annual"
        assert fact.page_no == 3
        assert fact.bbox_json == {"x": 1, "y": 2, "w": 3, "h": 4}
        assert fact.value_text == "1,234.50"
        assert fact.value_normalized == {"value": "1234.50"}
        assert fact.status == ExtractedFactStatusChoices.AUTO_APPROVED

    def test_routes_high_risk_fact_to_pending_review(self):
        FieldSchema.objects.create(
            field_path="fees.late",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Late fee",
            is_high_risk=True,
        )

        fact = persist_extracted_fact(
            run=self.run,
            field_path="fees.late",
            raw_value="500.00",
            page_no=2,
            bbox=None,
            confidence=Decimal("0.9900"),
        )

        assert fact.status == ExtractedFactStatusChoices.PENDING
        assert fact.value_normalized == {"value": "500.00"}

    def test_routes_low_confidence_fact_to_pending_review(self):
        FieldSchema.objects.create(
            field_path="benefits.concierge",
            data_type=FieldDataTypeChoices.BOOLEAN,
            validator_key="",
            description="Concierge benefit",
        )

        fact = persist_extracted_fact(
            run=self.run,
            field_path="benefits.concierge",
            raw_value="true",
            page_no=1,
            bbox=None,
            confidence=Decimal("0.6000"),
        )

        assert fact.status == ExtractedFactStatusChoices.PENDING
        assert fact.value_normalized == {"value": True}

    def test_rejects_value_outside_enum_schema(self):
        FieldSchema.objects.create(
            field_path="card.network",
            data_type=FieldDataTypeChoices.ENUM,
            validator_key="",
            description="Card network",
            enum_values=["VISA", "MASTERCARD"],
        )

        with pytest.raises(ValidationError, match="must be one of"):
            persist_extracted_fact(
                run=self.run,
                field_path="card.network",
                raw_value="AMEX",
                page_no=1,
                bbox=None,
                confidence=Decimal("0.9500"),
            )

        assert ExtractedFact.objects.count() == 0

    def test_runs_validator_key_against_normalized_value(self):
        FieldSchema.objects.create(
            field_path="fees.currency",
            data_type=FieldDataTypeChoices.STRING,
            validator_key="currency_code",
            description="Fee currency",
        )

        with pytest.raises(ValidationError, match="Currency code must be 8 characters or fewer"):
            persist_extracted_fact(
                run=self.run,
                field_path="fees.currency",
                raw_value="TOO-LONG-CURRENCY",
                page_no=1,
                bbox=None,
                confidence=Decimal("0.9700"),
            )

        assert ExtractedFact.objects.count() == 0
