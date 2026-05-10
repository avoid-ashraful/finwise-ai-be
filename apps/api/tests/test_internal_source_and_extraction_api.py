import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.catalog.factories import BankFactory
from apps.core.enums import (
    ExtractionRunStatusChoices,
    FetchMethodChoices,
    FieldDataTypeChoices,
)
from apps.extraction.models import ExtractedFact, ExtractionPrompt, ExtractionRun, FieldSchema
from apps.sources.factories import SourceDocumentFactory
from apps.sources.models import SourceDocument


@pytest.mark.django_db
class TestInternalSourceDocumentAPI:
    def setup_method(self):
        self.user = UserFactory()
        self.bank = BankFactory(slug="ebl")

    def test_upload_source_document_creates_manual_upload_revision(
        self,
        authed_api_client,
        settings,
        tmp_path,
    ):
        settings.SOURCE_ARCHIVE_ROOT = tmp_path
        client = authed_api_client(self.user)
        upload = SimpleUploadedFile(
            "schedule-of-charges.pdf",
            b"pdf-bytes-v1",
            content_type="application/pdf",
        )

        response = client.post(
            "/api/v1/internal/source-documents/upload/",
            {
                "bank_id": str(self.bank.id),
                "url": "https://www.ebl.com.bd/cards/schedule-of-charges.pdf",
                "file": upload,
            },
            format="multipart",
        )

        assert response.status_code == 201
        document = SourceDocument.objects.get()
        assert response.json() == {
            "id": str(document.id),
            "url": document.url,
            "final_url": document.final_url,
            "mime": "application/pdf",
            "fetch_method": FetchMethodChoices.MANUAL_UPLOAD,
            "version": 1,
            "byte_size": len(b"pdf-bytes-v1"),
        }

    def test_source_document_detail_includes_extraction_run_count(self, authed_api_client):
        document = SourceDocumentFactory(bank=self.bank)
        ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="extract facts",
        )
        ExtractionRun.objects.create(
            source_document=document,
            prompt=ExtractionPrompt.objects.get(key="card-facts", version=1),
            model_id="claude-4",
            status=ExtractionRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        client = authed_api_client(self.user)

        response = client.get(f"/api/v1/internal/source-documents/{document.id}/")

        assert response.status_code == 200
        assert response.json()["extraction_run_count"] == 1


@pytest.mark.django_db
class TestInternalExtractionRunAPI:
    def setup_method(self):
        self.user = UserFactory()
        self.bank = BankFactory()
        self.document = SourceDocumentFactory(bank=self.bank)
        self.prompt = ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="extract facts",
        )

    def test_create_extraction_run_for_document(self, authed_api_client):
        client = authed_api_client(self.user)

        response = client.post(
            f"/api/v1/internal/source-documents/{self.document.id}/extraction-runs/",
            {"prompt_id": str(self.prompt.id), "model_id": "claude-4-sonnet"},
            format="json",
        )

        assert response.status_code == 201
        run = ExtractionRun.objects.get()
        assert response.json() == {
            "id": str(run.id),
            "status": ExtractionRunStatusChoices.RUNNING,
            "model_id": "claude-4-sonnet",
            "prompt": {"id": str(self.prompt.id), "key": "card-facts", "version": 1},
            "facts_count": 0,
        }

    def test_list_extraction_runs_for_document_returns_latest_first(self, authed_api_client):
        older = ExtractionRun.objects.create(
            source_document=self.document,
            prompt=self.prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        newer = ExtractionRun.objects.create(
            source_document=self.document,
            prompt=self.prompt,
            model_id="gpt-5.4",
            status=ExtractionRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )
        client = authed_api_client(self.user)

        response = client.get(
            f"/api/v1/internal/source-documents/{self.document.id}/extraction-runs/"
        )

        assert response.status_code == 200
        assert response.json()["results"][0]["id"] == str(newer.id)
        assert response.json()["results"][1]["id"] == str(older.id)

    def test_extraction_run_detail_reflects_ingested_facts_and_success(self, authed_api_client):
        FieldSchema.objects.create(
            field_path="fees.annual",
            data_type=FieldDataTypeChoices.DECIMAL,
            validator_key="",
            description="Annual fee",
        )
        run = ExtractionRun.objects.create(
            source_document=self.document,
            prompt=self.prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        client = authed_api_client(self.user)

        ingest_response = client.post(
            f"/api/v1/internal/extraction-runs/{run.id}/facts/",
            {
                "facts": [
                    {
                        "field_path": "fees.annual",
                        "raw_value": "1000.00",
                        "page_no": 1,
                        "bbox": None,
                        "confidence": "0.9800",
                    }
                ]
            },
            format="json",
        )
        assert ingest_response.status_code == 201

        response = client.get(f"/api/v1/internal/extraction-runs/{run.id}/")

        assert response.status_code == 200
        run.refresh_from_db()
        assert run.status == ExtractionRunStatusChoices.SUCCEEDED
        assert ExtractedFact.objects.filter(extraction_run=run).count() == 1
        assert response.json()["facts_count"] == 1
        assert response.json()["status"] == ExtractionRunStatusChoices.SUCCEEDED
