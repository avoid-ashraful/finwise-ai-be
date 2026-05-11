from pathlib import Path

import pytest
from django.utils import timezone

from apps.catalog.factories import BankFactory
from apps.core.enums import BankDataSourceKindChoices, CrawlRunStatusChoices
from apps.crawl.fetcher.base import FetchResult
from apps.crawl.fetcher.registry import get_fetcher
from apps.crawl.models import CrawlJob, CrawlRun
from apps.crawl.strategies.registry import get_strategy
from apps.crawl.tasks import run_crawl_job
from apps.sources.factories import BankDataSourceFactory


class StaticFetcher:
    def __init__(self, *, content_type: str, body: bytes):
        self.content_type = content_type
        self.body = body

    def fetch(self, url: str, *, method: str = "GET") -> FetchResult:
        return FetchResult(
            url=url,
            final_url=url,
            status_code=200,
            content_type=self.content_type,
            body=self.body,
        )


@pytest.mark.django_db
class TestCrawlerPipeline:
    def test_default_registries_expose_concrete_fetchers_and_strategies(self):
        assert get_fetcher("HTTPX").__class__.__name__ == "HttpxFetcher"
        assert get_fetcher("PLAYWRIGHT").__class__.__name__ == "PlaywrightFetcher"
        assert get_strategy("generic_table_pdf").__class__.__name__ == "GenericTablePdfStrategy"

    def test_run_crawl_job_extracts_and_persists_parsed_text_for_html_documents(
        self,
        monkeypatch,
        settings,
        tmp_path,
    ):
        settings.SOURCE_ARCHIVE_ROOT = tmp_path
        bank = BankFactory(slug="ebl")
        source = BankDataSourceFactory(
            bank=bank,
            kind=BankDataSourceKindChoices.PRODUCT_PAGE,
            discovery_url="https://bank.example.com/cards/signature",
            strategy_key="generic_table_pdf",
            requires_browser=False,
        )
        monkeypatch.setitem(
            __import__("apps.crawl.fetcher.registry", fromlist=["FETCHERS"]).FETCHERS,
            "HTTPX",
            StaticFetcher(
                content_type="text/html",
                body=b"<html><body><h1>EBL Signature</h1><p>Annual fee BDT 5000</p></body></html>",
            ),
        )

        run = CrawlRun.objects.create(
            trigger_type="MANUAL",
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        job = CrawlJob.objects.create(run=run, data_source=source)

        run_crawl_job(str(job.id))

        job.refresh_from_db()
        document = job.produced_source_document
        assert document is not None
        assert document.parsed_text_storage_key
        parsed_path = Path(tmp_path) / document.parsed_text_storage_key
        assert parsed_path.exists()
        parsed_text = parsed_path.read_text()
        assert "EBL Signature" in parsed_text
        assert "Annual fee BDT 5000" in parsed_text
        assert document.ocr_text_storage_key == ""

    def test_run_crawl_job_runs_ocr_fallback_when_parsed_text_is_too_thin(
        self,
        monkeypatch,
        settings,
        tmp_path,
    ):
        settings.SOURCE_ARCHIVE_ROOT = tmp_path
        bank = BankFactory(slug="scb")
        source = BankDataSourceFactory(
            bank=bank,
            kind=BankDataSourceKindChoices.SCHEDULE_OF_CHARGES,
            discovery_url="https://bank.example.com/scanned.pdf",
            strategy_key="generic_table_pdf",
            requires_browser=False,
        )
        monkeypatch.setitem(
            __import__("apps.crawl.fetcher.registry", fromlist=["FETCHERS"]).FETCHERS,
            "HTTPX",
            StaticFetcher(content_type="application/pdf", body=b"%PDF-1.4 scanned"),
        )

        from apps.crawl.pipeline import document_text as document_text_module

        monkeypatch.setattr(
            document_text_module,
            "extract_parsed_text",
            lambda *, content, mime_type, source_url: document_text_module.ParsedDocument(
                text="tiny",
                page_count=1,
                table_chunks=[],
            ),
        )
        monkeypatch.setattr(
            document_text_module,
            "run_ocr_on_document_bytes",
            lambda *, content, mime_type: "annual fee from ocr",
        )

        run = CrawlRun.objects.create(
            trigger_type="MANUAL",
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        job = CrawlJob.objects.create(run=run, data_source=source)

        run_crawl_job(str(job.id))

        job.refresh_from_db()
        document = job.produced_source_document
        assert document is not None
        assert document.ocr_text_storage_key
        ocr_path = Path(tmp_path) / document.ocr_text_storage_key
        assert ocr_path.exists()
        assert ocr_path.read_text() == "annual fee from ocr"
