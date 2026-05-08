from django.db import models

from apps.core.enums import BankDataSourceKindChoices, FetchMethodChoices
from apps.core.models import BaseModel


class BankDataSource(BaseModel):
    bank = models.ForeignKey("catalog.Bank", on_delete=models.CASCADE, related_name="data_sources")
    kind = models.CharField(max_length=32, choices=BankDataSourceKindChoices.choices)
    discovery_url = models.URLField(max_length=1024)
    strategy_key = models.CharField(max_length=100)
    requires_browser = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    failed_attempt_count = models.PositiveIntegerField(default=0)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_successful_run_at = models.DateTimeField(null=True, blank=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["bank", "kind", "discovery_url"],
                name="uniq_data_source_bank_kind_url",
            )
        ]
        indexes = [models.Index(fields=["bank", "is_active"])]

    def __str__(self) -> str:
        return f"{self.bank} - {self.kind}"


class SourceDocument(BaseModel):
    bank = models.ForeignKey(
        "catalog.Bank",
        on_delete=models.PROTECT,
        related_name="source_documents",
    )
    data_source = models.ForeignKey(
        BankDataSource,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_documents",
    )
    url = models.URLField(max_length=2048)
    final_url = models.URLField(max_length=2048, blank=True)
    mime = models.CharField(max_length=255, blank=True)
    http_status = models.PositiveIntegerField(null=True, blank=True)
    content_hash = models.CharField(max_length=64)
    bytes_storage_key = models.CharField(max_length=1024)
    parsed_text_storage_key = models.CharField(max_length=1024, blank=True)
    ocr_text_storage_key = models.CharField(max_length=1024, blank=True)
    byte_size = models.BigIntegerField(null=True, blank=True)
    page_count = models.PositiveIntegerField(null=True, blank=True)
    etag = models.CharField(max_length=255, blank=True)
    last_modified_header = models.CharField(max_length=255, blank=True)
    fetch_method = models.CharField(max_length=32, choices=FetchMethodChoices.choices)
    fetched_at = models.DateTimeField()
    last_seen_at = models.DateTimeField(null=True, blank=True)
    effective_date_detected = models.DateField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    supersedes = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="superseded_docs",
    )
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["bank", "url", "content_hash"],
                name="uniq_source_document_bank_url_hash",
            )
        ]
        indexes = [
            models.Index(fields=["content_hash"]),
            models.Index(fields=["bank", "fetched_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.bank} - {self.url}"


class ScheduleChargeURLCandidate(BaseModel):
    bank = models.ForeignKey(
        "catalog.Bank",
        on_delete=models.CASCADE,
        related_name="schedule_charge_candidates",
    )
    candidate_url = models.URLField(max_length=2048)
    discovered_in_url = models.URLField(max_length=2048, blank=True)
    score = models.DecimalField(max_digits=6, decimal_places=4, default=0)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["bank", "candidate_url"],
                name="uniq_schedule_candidate_bank_url",
            )
        ]
        indexes = [models.Index(fields=["bank", "score"])]

    def __str__(self) -> str:
        return self.candidate_url
