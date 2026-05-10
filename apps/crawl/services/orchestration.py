from django.db import transaction
from django.utils import timezone

from apps.core.enums import CrawlJobStatusChoices, CrawlRunStatusChoices
from apps.crawl.models import CrawlJob, CrawlRun
from apps.sources.models import BankDataSource


def create_crawl_run(*, trigger_type: str, triggered_by=None, data_source_ids=None) -> CrawlRun:
    sources = BankDataSource.objects.filter(is_active=True)
    if data_source_ids:
        sources = sources.filter(id__in=data_source_ids)

    run = CrawlRun.objects.create(
        trigger_type=trigger_type,
        status=CrawlRunStatusChoices.RUNNING,
        started_at=timezone.now(),
        triggered_by=triggered_by,
        stats_json={"failed": 0, "queued": sources.count(), "skipped_unchanged": 0, "succeeded": 0},
    )

    with transaction.atomic():
        jobs = [
            CrawlJob(
                run=run,
                data_source=source,
                status=CrawlJobStatusChoices.QUEUED,
            )
            for source in sources
        ]
        CrawlJob.objects.bulk_create(jobs)

    return run
