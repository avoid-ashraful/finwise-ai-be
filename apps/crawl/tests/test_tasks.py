import pytest
from django.utils import timezone

from apps.catalog.factories import BankFactory
from apps.core.enums import (
    BankDataSourceKindChoices,
    CrawlJobStatusChoices,
    CrawlRunStatusChoices,
    CrawlTriggerChoices,
    FetchMethodChoices,
)
from apps.crawl.fetcher.base import FetchResult
from apps.crawl.models import CrawlJob, CrawlRun
from apps.crawl.tasks import run_crawl_job, run_crawl_run
from apps.sources.factories import BankDataSourceFactory
from apps.sources.models import SourceDocument


class StaticStrategy:
    def discover_urls(self, data_source):
        return [data_source.discovery_url]


class StaticFetcher:
    def __init__(self, payloads):
        self.payloads = payloads

    def fetch(self, url: str, *, method: str = "GET") -> FetchResult:
        body = self.payloads[url]
        return FetchResult(
            url=url,
            final_url=url,
            status_code=200,
            content_type="application/pdf",
            body=body,
        )


class ExplodingFetcher:
    def fetch(self, url: str, *, method: str = "GET") -> FetchResult:
        raise RuntimeError(f"boom for {url}")


@pytest.mark.django_db
class TestCrawlTasks:
    def setup_method(self):
        self.bank = BankFactory(slug="ebl")
        self.first_source = BankDataSourceFactory(
            bank=self.bank,
            kind=BankDataSourceKindChoices.SCHEDULE_OF_CHARGES,
            discovery_url="https://bank.example.com/source/charges.pdf",
            strategy_key="generic_table_pdf",
            is_active=True,
        )
        self.second_source = BankDataSourceFactory(
            bank=self.bank,
            kind=BankDataSourceKindChoices.PRODUCT_PAGE,
            discovery_url="https://bank.example.com/source/card-page.html",
            strategy_key="generic_table_pdf",
            is_active=True,
        )

    def test_run_crawl_run_processes_queued_jobs_and_updates_run_stats(
        self,
        monkeypatch,
        settings,
        tmp_path,
    ):
        settings.SOURCE_ARCHIVE_ROOT = tmp_path
        payloads = {
            self.first_source.discovery_url: b"pdf bytes",
            self.second_source.discovery_url: b"html bytes",
        }
        monkeypatch.setitem(
            __import__("apps.crawl.fetcher.registry", fromlist=["FETCHERS"]).FETCHERS,
            FetchMethodChoices.HTTPX,
            StaticFetcher(payloads),
        )
        monkeypatch.setitem(
            __import__("apps.crawl.strategies.registry", fromlist=["STRATEGIES"]).STRATEGIES,
            "generic_table_pdf",
            StaticStrategy(),
        )

        run = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.MANUAL,
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        first_job = CrawlJob.objects.create(run=run, data_source=self.first_source)
        second_job = CrawlJob.objects.create(run=run, data_source=self.second_source)

        run_crawl_run(str(run.id))

        run.refresh_from_db()
        first_job.refresh_from_db()
        second_job.refresh_from_db()
        self.first_source.refresh_from_db()
        self.second_source.refresh_from_db()

        assert run.status == CrawlRunStatusChoices.SUCCEEDED
        assert run.finished_at is not None
        assert run.stats_json == {
            "failed": 0,
            "queued": 0,
            "skipped_unchanged": 0,
            "succeeded": 2,
        }
        assert first_job.status == CrawlJobStatusChoices.SUCCEEDED
        assert second_job.status == CrawlJobStatusChoices.SUCCEEDED
        assert first_job.produced_source_document is not None
        assert second_job.produced_source_document is not None
        assert self.first_source.last_run_at is not None
        assert self.first_source.last_successful_run_at is not None
        assert self.first_source.failed_attempt_count == 0
        assert self.second_source.last_run_at is not None
        assert SourceDocument.objects.count() == 2

    def test_run_crawl_job_marks_identical_document_as_skipped_unchanged(
        self,
        monkeypatch,
        settings,
        tmp_path,
    ):
        settings.SOURCE_ARCHIVE_ROOT = tmp_path
        monkeypatch.setitem(
            __import__("apps.crawl.fetcher.registry", fromlist=["FETCHERS"]).FETCHERS,
            FetchMethodChoices.HTTPX,
            StaticFetcher({self.first_source.discovery_url: b"same payload"}),
        )
        monkeypatch.setitem(
            __import__("apps.crawl.strategies.registry", fromlist=["STRATEGIES"]).STRATEGIES,
            "generic_table_pdf",
            StaticStrategy(),
        )

        first_run = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.MANUAL,
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        first_job = CrawlJob.objects.create(run=first_run, data_source=self.first_source)
        run_crawl_job(str(first_job.id))
        first_job.refresh_from_db()
        assert SourceDocument.objects.count() == 1

        second_run = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.RETRY,
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        second_job = CrawlJob.objects.create(run=second_run, data_source=self.first_source)

        run_crawl_job(str(second_job.id))

        second_job.refresh_from_db()
        assert second_job.status == CrawlJobStatusChoices.SKIPPED_UNCHANGED
        assert SourceDocument.objects.count() == 1
        assert second_job.produced_source_document_id == first_job.produced_source_document_id

    def test_run_crawl_job_captures_fetch_failures(self, monkeypatch):
        monkeypatch.setitem(
            __import__("apps.crawl.fetcher.registry", fromlist=["FETCHERS"]).FETCHERS,
            FetchMethodChoices.HTTPX,
            ExplodingFetcher(),
        )
        monkeypatch.setitem(
            __import__("apps.crawl.strategies.registry", fromlist=["STRATEGIES"]).STRATEGIES,
            "generic_table_pdf",
            StaticStrategy(),
        )
        run = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.MANUAL,
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        job = CrawlJob.objects.create(run=run, data_source=self.first_source)

        run_crawl_job(str(job.id))

        job.refresh_from_db()
        self.first_source.refresh_from_db()
        assert job.status == CrawlJobStatusChoices.FAILED
        assert job.error_class == "RuntimeError"
        assert "boom for" in job.error_message
        assert job.finished_at is not None
        assert self.first_source.failed_attempt_count == 1
        assert self.first_source.last_run_at is not None
