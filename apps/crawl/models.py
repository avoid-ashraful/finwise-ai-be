from django.db import models

from apps.core.enums import CrawlJobStatusChoices, CrawlRunStatusChoices, CrawlTriggerChoices
from apps.core.models import BaseModel


class CrawlRun(BaseModel):
    trigger_type = models.CharField(max_length=32, choices=CrawlTriggerChoices.choices)
    status = models.CharField(
        max_length=32,
        choices=CrawlRunStatusChoices.choices,
        default=CrawlRunStatusChoices.RUNNING,
    )
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    stats_json = models.JSONField(default=dict, blank=True)
    triggered_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_crawl_runs",
    )

    def __str__(self) -> str:
        return f"CrawlRun {self.id} ({self.status})"


class CrawlJob(BaseModel):
    run = models.ForeignKey(CrawlRun, on_delete=models.CASCADE, related_name="jobs")
    data_source = models.ForeignKey(
        "sources.BankDataSource",
        on_delete=models.PROTECT,
        related_name="crawl_jobs",
    )
    status = models.CharField(
        max_length=32,
        choices=CrawlJobStatusChoices.choices,
        default=CrawlJobStatusChoices.QUEUED,
    )
    attempts = models.PositiveIntegerField(default=0)
    fetcher_name = models.CharField(max_length=50, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error_class = models.CharField(max_length=255, blank=True)
    error_message = models.TextField(blank=True)
    produced_source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="produced_by_jobs",
    )

    class Meta:
        indexes = [
            models.Index(fields=["run", "status"]),
            models.Index(fields=["data_source", "started_at"]),
        ]

    def __str__(self) -> str:
        return f"CrawlJob {self.id} ({self.status})"
