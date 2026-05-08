from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.factories import BankFactory
from apps.core.enums import FetchMethodChoices
from apps.crawl.storage.document_writer import write_source_document
from apps.sources.factories import BankDataSourceFactory
from apps.sources.models import SourceDocument


class FakeStorageClient:
    def __init__(self):
        self.payloads = {}
        self.write_calls = []

    def write_bytes(self, key: str, content: bytes) -> None:
        self.write_calls.append((key, content))
        self.payloads.setdefault(key, content)


class FailingStorageClient:
    def write_bytes(self, key: str, content: bytes) -> None:
        raise RuntimeError("storage unavailable")


@pytest.mark.django_db
class TestWriteSourceDocument:
    def setup_method(self):
        self.bank = BankFactory(slug="ebl")
        self.data_source = BankDataSourceFactory(bank=self.bank)
        self.storage_client = FakeStorageClient()
        self.url = "https://www.ebl.com.bd/cards/schedule-of-charges.pdf"
        self.final_url = "https://cdn.ebl.com.bd/cards/schedule-of-charges.pdf"

    def test_creates_document_and_archives_new_bytes(self):
        fetched_at = timezone.now()
        content = b"schedule charges v1"

        document = write_source_document(
            bank=self.bank,
            data_source=self.data_source,
            url=self.url,
            final_url=self.final_url,
            content=content,
            mime="application/pdf",
            http_status=200,
            fetch_method=FetchMethodChoices.HTTPX,
            fetched_at=fetched_at,
            storage_client=self.storage_client,
        )

        assert SourceDocument.objects.count() == 1
        document.refresh_from_db()
        assert document.bank == self.bank
        assert document.data_source == self.data_source
        assert document.url == self.url
        assert document.final_url == self.final_url
        assert document.mime == "application/pdf"
        assert document.http_status == 200
        assert document.fetch_method == FetchMethodChoices.HTTPX
        assert document.fetched_at == fetched_at
        assert document.last_seen_at == fetched_at
        assert document.byte_size == len(content)
        assert document.version == 1
        assert document.supersedes is None
        assert document.archived_at is None
        assert document.bytes_storage_key in self.storage_client.payloads
        assert self.storage_client.payloads[document.bytes_storage_key] == content
        assert len(self.storage_client.write_calls) == 1

    def test_reuses_existing_document_for_identical_content(self):
        first_fetch = timezone.now()
        second_fetch = first_fetch + timedelta(hours=2)
        content = b"unchanged schedule"

        first_document = write_source_document(
            bank=self.bank,
            data_source=self.data_source,
            url=self.url,
            final_url=self.final_url,
            content=content,
            mime="application/pdf",
            http_status=200,
            fetch_method=FetchMethodChoices.HTTPX,
            fetched_at=first_fetch,
            storage_client=self.storage_client,
        )

        second_document = write_source_document(
            bank=self.bank,
            data_source=self.data_source,
            url=self.url,
            final_url=self.final_url,
            content=content,
            mime="application/pdf",
            http_status=200,
            fetch_method=FetchMethodChoices.HTTPX,
            fetched_at=second_fetch,
            storage_client=self.storage_client,
        )

        assert SourceDocument.objects.count() == 1
        assert second_document.pk == first_document.pk
        second_document.refresh_from_db()
        assert second_document.fetched_at == first_fetch
        assert second_document.last_seen_at == second_fetch
        assert second_document.version == 1
        assert len(self.storage_client.write_calls) == 1

    def test_preserves_existing_metadata_when_identical_refetch_omits_optional_fields(self):
        first_fetch = timezone.now()
        second_fetch = first_fetch + timedelta(hours=2)
        content = b"unchanged schedule"

        original_document = write_source_document(
            bank=self.bank,
            data_source=self.data_source,
            url=self.url,
            final_url=self.final_url,
            content=content,
            mime="application/pdf",
            http_status=200,
            fetch_method=FetchMethodChoices.HTTPX,
            fetched_at=first_fetch,
            etag="etag-v1",
            last_modified_header="Fri, 09 May 2026 00:00:00 GMT",
            storage_client=self.storage_client,
        )

        refreshed_document = write_source_document(
            bank=self.bank,
            url=self.url,
            content=content,
            fetched_at=second_fetch,
            fetch_method=FetchMethodChoices.HTTPX,
            storage_client=self.storage_client,
        )

        assert refreshed_document.pk == original_document.pk
        refreshed_document.refresh_from_db()
        assert refreshed_document.data_source == self.data_source
        assert refreshed_document.final_url == self.final_url
        assert refreshed_document.mime == "application/pdf"
        assert refreshed_document.http_status == 200
        assert refreshed_document.etag == "etag-v1"
        assert refreshed_document.last_modified_header == "Fri, 09 May 2026 00:00:00 GMT"
        assert refreshed_document.last_seen_at == second_fetch
        assert len(self.storage_client.write_calls) == 1

    def test_creates_new_revision_when_content_changes(self):
        first_fetch = timezone.now()
        second_fetch = first_fetch + timedelta(days=1)

        first_document = write_source_document(
            bank=self.bank,
            data_source=self.data_source,
            url=self.url,
            final_url=self.final_url,
            content=b"schedule charges v1",
            mime="application/pdf",
            http_status=200,
            fetch_method=FetchMethodChoices.HTTPX,
            fetched_at=first_fetch,
            storage_client=self.storage_client,
        )

        second_document = write_source_document(
            bank=self.bank,
            data_source=self.data_source,
            url=self.url,
            final_url=self.final_url,
            content=b"schedule charges v2",
            mime="application/pdf",
            http_status=200,
            fetch_method=FetchMethodChoices.HTTPX,
            fetched_at=second_fetch,
            storage_client=self.storage_client,
        )

        assert SourceDocument.objects.count() == 2
        first_document.refresh_from_db()
        second_document.refresh_from_db()
        assert second_document.pk != first_document.pk
        assert second_document.supersedes == first_document
        assert second_document.version == 2
        assert second_document.last_seen_at == second_fetch
        assert first_document.archived_at == second_fetch
        assert second_document.bytes_storage_key != first_document.bytes_storage_key
        assert len(self.storage_client.write_calls) == 2

    def test_rolls_back_when_storage_write_fails(self):
        with pytest.raises(RuntimeError, match="storage unavailable"):
            write_source_document(
                bank=self.bank,
                data_source=self.data_source,
                url=self.url,
                final_url=self.final_url,
                content=b"schedule charges v1",
                mime="application/pdf",
                http_status=200,
                fetch_method=FetchMethodChoices.HTTPX,
                fetched_at=timezone.now(),
                storage_client=FailingStorageClient(),
            )

        assert SourceDocument.objects.count() == 0
