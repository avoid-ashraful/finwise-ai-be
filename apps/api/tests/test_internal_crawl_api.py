import pytest
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.catalog.factories import BankFactory
from apps.core.enums import (
    BankDataSourceKindChoices,
    CrawlRunStatusChoices,
    CrawlTriggerChoices,
    FetchMethodChoices,
)
from apps.crawl.fetcher.base import FetchResult
from apps.crawl.models import CrawlRun
from apps.sources.factories import BankDataSourceFactory


class StaticStrategy:
    def discover_urls(self, data_source):
        return [data_source.discovery_url]


class StaticFetcher:
    def fetch(self, url: str, *, method: str = "GET") -> FetchResult:
        return FetchResult(
            url=url,
            final_url=url,
            status_code=200,
            content_type="application/pdf",
            body=b"crawl payload",
        )


@pytest.mark.django_db
class TestInternalCrawlAPI:
    def setup_method(self):
        self.bank = BankFactory()
        self.reviewer = UserFactory()
        self.first_source = BankDataSourceFactory(
            bank=self.bank,
            kind=BankDataSourceKindChoices.SCHEDULE_OF_CHARGES,
            strategy_key="generic_table_pdf",
            discovery_url="https://bank.example.com/docs/charges.pdf",
        )
        self.second_source = BankDataSourceFactory(
            bank=self.bank,
            kind=BankDataSourceKindChoices.PRODUCT_PAGE,
            strategy_key="generic_table_pdf",
            discovery_url="https://bank.example.com/docs/page.html",
        )

    def test_create_crawl_run_triggers_jobs_and_returns_detail(
        self,
        authed_api_client,
        monkeypatch,
        settings,
        tmp_path,
    ):
        settings.SOURCE_ARCHIVE_ROOT = tmp_path
        monkeypatch.setitem(
            __import__("apps.crawl.fetcher.registry", fromlist=["FETCHERS"]).FETCHERS,
            FetchMethodChoices.HTTPX,
            StaticFetcher(),
        )
        monkeypatch.setitem(
            __import__("apps.crawl.strategies.registry", fromlist=["STRATEGIES"]).STRATEGIES,
            "generic_table_pdf",
            StaticStrategy(),
        )
        client = authed_api_client(self.reviewer)

        response = client.post(
            "/api/v1/internal/crawl-runs/",
            {
                "trigger_type": CrawlTriggerChoices.MANUAL,
                "data_source_ids": [str(self.first_source.id), str(self.second_source.id)],
            },
            format="json",
        )

        assert response.status_code == 201
        payload = response.json()
        assert payload["trigger_type"] == CrawlTriggerChoices.MANUAL
        assert payload["status"] == CrawlRunStatusChoices.SUCCEEDED
        assert payload["stats"] == {
            "failed": 0,
            "queued": 0,
            "skipped_unchanged": 0,
            "succeeded": 2,
        }
        assert len(payload["jobs"]) == 2
        assert CrawlRun.objects.count() == 1

    def test_list_crawl_runs_returns_latest_first(self, authed_api_client):
        older = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.MANUAL,
            status=CrawlRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )
        newer = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.RETRY,
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        client = authed_api_client(self.reviewer)

        response = client.get("/api/v1/internal/crawl-runs/")

        assert response.status_code == 200
        assert response.json()["results"][0]["id"] == str(newer.id)
        assert response.json()["results"][1]["id"] == str(older.id)

    def test_get_crawl_run_detail_includes_jobs(self, authed_api_client):
        run = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.MANUAL,
            status=CrawlRunStatusChoices.RUNNING,
            started_at=timezone.now(),
            stats_json={
                "failed": 0,
                "queued": 2,
                "skipped_unchanged": 0,
                "succeeded": 0,
            },
            triggered_by=self.reviewer,
        )
        run.jobs.create(data_source=self.first_source)
        run.jobs.create(data_source=self.second_source)
        client = authed_api_client(self.reviewer)

        response = client.get(f"/api/v1/internal/crawl-runs/{run.id}/")

        assert response.status_code == 200
        payload = response.json()
        assert payload["id"] == str(run.id)
        assert payload["stats"] == {
            "failed": 0,
            "queued": 2,
            "skipped_unchanged": 0,
            "succeeded": 0,
        }
        assert len(payload["jobs"]) == 2
