from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.core.enums import CrawlJobStatusChoices, CrawlRunStatusChoices, FetchMethodChoices
from apps.crawl.fetcher.registry import get_fetcher
from apps.crawl.models import CrawlJob, CrawlRun
from apps.crawl.pipeline import document_text
from apps.crawl.storage.document_writer import write_source_document
from apps.crawl.strategies.registry import get_strategy


@shared_task
def run_crawl_run(run_id: str):
    run = CrawlRun.objects.get(id=run_id)
    for job in run.jobs.filter(status=CrawlJobStatusChoices.QUEUED).order_by("created_at"):
        run_crawl_job(str(job.id))

    stats = _build_run_stats(run)
    run.status = _resolve_run_status(stats)
    run.stats_json = stats
    run.finished_at = timezone.now()
    run.save(update_fields=["status", "stats_json", "finished_at", "updated_at"])
    return str(run.id)


@shared_task
def run_crawl_job(job_id: str):
    job = CrawlJob.objects.select_related("run", "data_source", "data_source__bank").get(id=job_id)
    data_source = job.data_source
    started_at = timezone.now()
    method = (
        FetchMethodChoices.PLAYWRIGHT if data_source.requires_browser else FetchMethodChoices.HTTPX
    )
    strategy = get_strategy(data_source.strategy_key)
    fetcher = get_fetcher(method)

    job.status = CrawlJobStatusChoices.RUNNING
    job.fetcher_name = getattr(fetcher, "__class__", type(fetcher)).__name__
    job.attempts += 1
    job.started_at = started_at
    job.error_class = ""
    job.error_message = ""
    job.save(
        update_fields=[
            "status",
            "fetcher_name",
            "attempts",
            "started_at",
            "error_class",
            "error_message",
            "updated_at",
        ]
    )

    try:
        candidate_urls = strategy.discover_urls(data_source)
        target_url = candidate_urls[0] if candidate_urls else data_source.discovery_url
        result = fetcher.fetch(target_url)
        with transaction.atomic():
            document = write_source_document(
                bank=data_source.bank,
                data_source=data_source,
                url=result.url,
                final_url=result.final_url,
                content=result.body,
                fetched_at=started_at,
                fetch_method=method,
                mime=result.content_type,
                http_status=result.status_code,
            )
            if document.fetched_at == started_at:
                parsed = document_text.extract_parsed_text(
                    content=result.body,
                    mime_type=result.content_type,
                    source_url=result.final_url,
                )
                ocr_text = ""
                should_run_ocr = getattr(strategy, "should_run_ocr", None)
                if should_run_ocr is not None and should_run_ocr(document, parsed.text):
                    ocr_text = document_text.run_ocr_on_document_bytes(
                        content=result.body,
                        mime_type=result.content_type,
                    )
                document_text.persist_parsed_outputs(document=document, parsed=parsed, ocr_text=ocr_text)
            job.produced_source_document = document
            job.finished_at = timezone.now()
            job.status = (
                CrawlJobStatusChoices.SUCCEEDED
                if document.fetched_at == started_at
                else CrawlJobStatusChoices.SKIPPED_UNCHANGED
            )
            job.save(
                update_fields=[
                    "produced_source_document",
                    "finished_at",
                    "status",
                    "updated_at",
                ]
            )

            data_source.last_run_at = started_at
            if job.status == CrawlJobStatusChoices.SUCCEEDED:
                data_source.last_successful_run_at = job.finished_at
            elif job.status == CrawlJobStatusChoices.SKIPPED_UNCHANGED:
                data_source.last_successful_run_at = started_at
            data_source.failed_attempt_count = 0
            data_source.save(
                update_fields=[
                    "last_run_at",
                    "last_successful_run_at",
                    "failed_attempt_count",
                    "updated_at",
                ]
            )
    except Exception as exc:
        job.status = CrawlJobStatusChoices.FAILED
        job.finished_at = timezone.now()
        job.error_class = exc.__class__.__name__
        job.error_message = str(exc)
        job.save(
            update_fields=[
                "status",
                "finished_at",
                "error_class",
                "error_message",
                "updated_at",
            ]
        )

        data_source.failed_attempt_count += 1
        data_source.last_run_at = started_at
        data_source.save(update_fields=["failed_attempt_count", "last_run_at", "updated_at"])

    return str(job.id)


def _build_run_stats(run: CrawlRun) -> dict[str, int]:
    jobs = list(run.jobs.values_list("status", flat=True))
    return {
        "failed": jobs.count(CrawlJobStatusChoices.FAILED),
        "queued": jobs.count(CrawlJobStatusChoices.QUEUED),
        "skipped_unchanged": jobs.count(CrawlJobStatusChoices.SKIPPED_UNCHANGED),
        "succeeded": jobs.count(CrawlJobStatusChoices.SUCCEEDED),
    }


def _resolve_run_status(stats: dict[str, int]) -> str:
    if stats["failed"] and stats["succeeded"] == 0 and stats["skipped_unchanged"] == 0:
        return CrawlRunStatusChoices.FAILED
    if stats["failed"]:
        return CrawlRunStatusChoices.PARTIAL
    return CrawlRunStatusChoices.SUCCEEDED
