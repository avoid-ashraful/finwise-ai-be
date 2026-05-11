import pytest
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.api.models import DataIssueReport
from apps.catalog.factories import BankFactory
from apps.catalog.models import CreditCard, OfferVariant
from apps.core.enums import (
    CardStatusChoices,
    CrawlJobStatusChoices,
    CrawlRunStatusChoices,
    CrawlTriggerChoices,
    NetworkChoices,
    OfferVariantStatusChoices,
)
from apps.crawl.models import CrawlJob, CrawlRun
from apps.sources.factories import BankDataSourceFactory, SourceDocumentFactory


@pytest.mark.django_db
class TestObservabilityAndChangesAPI:
    def _create_card(self, *, bank, slug="ebl-signature"):
        return CreditCard.objects.create(
            bank=bank,
            slug=slug,
            display_name=slug.replace("-", " ").title(),
            network=NetworkChoices.VISA,
            tier="SIGNATURE",
            status=CardStatusChoices.PUBLISHED,
            last_verified_at=timezone.now() - timezone.timedelta(days=120),
        )

    def test_internal_observability_reports_stale_and_failure_metrics(self, authed_api_client):
        user = UserFactory()
        bank = BankFactory(slug="ebl")
        card = self._create_card(bank=bank)
        stale_document = SourceDocumentFactory(
            bank=bank,
            fetched_at=timezone.now() - timezone.timedelta(days=120),
            last_seen_at=timezone.now() - timezone.timedelta(days=120),
        )
        DataIssueReport.objects.create(card_slug=card.slug, detail="wrong fee")
        run = CrawlRun.objects.create(
            trigger_type=CrawlTriggerChoices.MANUAL,
            status=CrawlRunStatusChoices.FAILED,
            started_at=timezone.now(),
        )
        CrawlJob.objects.create(
            run=run,
            data_source=BankDataSourceFactory(bank=bank),
            status=CrawlJobStatusChoices.FAILED,
            error_class="RuntimeError",
            error_message="boom",
        )
        client = authed_api_client(user)

        response = client.get("/api/v1/internal/observability/")

        assert response.status_code == 200
        assert response.json()["stale_cards"] == 1
        assert response.json()["stale_source_documents"] == 1
        assert response.json()["open_data_issues"] == 1
        assert response.json()["failed_crawl_jobs"] == 1
        assert response.json()["staleness_threshold_days"] == 90

    def test_recent_changes_feed_returns_latest_published_variants(self, api_client):
        bank = BankFactory(slug="ebl")
        card = self._create_card(bank=bank, slug="ebl-one")
        source_document = SourceDocumentFactory(bank=bank)
        variant = OfferVariant.objects.create(
            card=card,
            version=3,
            status=OfferVariantStatusChoices.PUBLISHED,
            effective_from=timezone.now().date(),
            primary_source_document=source_document,
            published_at=timezone.now(),
        )

        response = api_client.get("/api/v1/recent-changes/")

        assert response.status_code == 200
        payload = response.json()
        assert payload["results"][0]["variant_id"] == str(variant.id)
        assert payload["results"][0]["card"]["slug"] == card.slug
        assert payload["results"][0]["source_document"]["url"] == source_document.url

    def test_card_history_marks_entries_stale_when_source_is_old(self, api_client):
        bank = BankFactory(slug="ebl")
        card = self._create_card(bank=bank, slug="ebl-old")
        old_source = SourceDocumentFactory(
            bank=bank,
            fetched_at=timezone.now() - timezone.timedelta(days=120),
            last_seen_at=timezone.now() - timezone.timedelta(days=120),
        )
        OfferVariant.objects.create(
            card=card,
            version=1,
            status=OfferVariantStatusChoices.PUBLISHED,
            effective_from=timezone.now().date(),
            primary_source_document=old_source,
            published_at=timezone.now() - timezone.timedelta(days=120),
        )

        response = api_client.get(f"/api/v1/cards/{card.slug}/history/")

        assert response.status_code == 200
        assert response.json()["history"][0]["is_stale"] is True
