import pytest
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.catalog.factories import BankFactory
from apps.core.enums import ExtractionRunStatusChoices, FieldDataTypeChoices
from apps.extraction.models import ExtractedFact, ExtractionPrompt, ExtractionRun, FieldSchema
from apps.sources.factories import SourceDocumentFactory


@pytest.mark.django_db
class TestInternalExtractionAPI:
    def setup_method(self):
        self.bank = BankFactory()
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
        self.user = UserFactory()

    def test_ingest_facts_persists_typed_facts_for_extraction_run(self, authed_api_client):
        FieldSchema.objects.create(
            field_path="fees.annual",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Annual fee",
        )
        FieldSchema.objects.create(
            field_path="benefits.concierge",
            data_type=FieldDataTypeChoices.BOOLEAN,
            validator_key="",
            description="Concierge",
        )
        client = authed_api_client(self.user)

        response = client.post(
            f"/api/v1/internal/extraction-runs/{self.run.id}/facts/",
            {
                "facts": [
                    {
                        "field_path": "fees.annual",
                        "raw_value": "1234.50",
                        "page_no": 2,
                        "bbox": {"x": 1, "y": 2, "w": 3, "h": 4},
                        "confidence": "0.9800",
                    },
                    {
                        "field_path": "benefits.concierge",
                        "raw_value": "true",
                        "page_no": 3,
                        "bbox": None,
                        "confidence": "0.6000",
                    },
                ]
            },
            format="json",
        )

        assert response.status_code == 201
        payload = response.json()
        assert len(payload["created"]) == 2
        annual_fact = ExtractedFact.objects.get(field_schema__field_path="fees.annual")
        concierge_fact = ExtractedFact.objects.get(field_schema__field_path="benefits.concierge")
        assert payload == {
            "created": [
                {
                    "id": str(annual_fact.id),
                    "field_path": "fees.annual",
                    "status": annual_fact.status,
                    "value": {"value": "1234.50"},
                },
                {
                    "id": str(concierge_fact.id),
                    "field_path": "benefits.concierge",
                    "status": concierge_fact.status,
                    "value": {"value": True},
                },
            ]
        }

    def test_ingest_facts_is_atomic_when_one_fact_is_invalid(self, authed_api_client):
        FieldSchema.objects.create(
            field_path="fees.annual",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Annual fee",
        )
        client = authed_api_client(self.user)

        response = client.post(
            f"/api/v1/internal/extraction-runs/{self.run.id}/facts/",
            {
                "facts": [
                    {
                        "field_path": "fees.annual",
                        "raw_value": "1234.50",
                        "page_no": 2,
                        "bbox": None,
                        "confidence": "0.9800",
                    },
                    {
                        "field_path": "fees.missing",
                        "raw_value": "500.00",
                        "page_no": 4,
                        "bbox": None,
                        "confidence": "0.9800",
                    },
                ]
            },
            format="json",
        )

        assert response.status_code == 400
        assert response.json() == {"detail": "FieldSchema matching query does not exist."}
        assert ExtractedFact.objects.count() == 0
