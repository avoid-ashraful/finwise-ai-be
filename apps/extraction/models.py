from django.db import models

from apps.core.enums import (
    ExtractedFactStatusChoices,
    ExtractionRunStatusChoices,
    FieldDataTypeChoices,
    ReviewDecisionChoices,
    ReviewTaskStatusChoices,
)
from apps.core.models import BaseModel


class FieldSchema(BaseModel):
    field_path = models.CharField(max_length=255, unique=True)
    data_type = models.CharField(max_length=32, choices=FieldDataTypeChoices.choices)
    enum_values = models.JSONField(default=list, blank=True)
    is_high_risk = models.BooleanField(default=False)
    validator_key = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    def __str__(self) -> str:
        return self.field_path


class ExtractionPrompt(BaseModel):
    key = models.CharField(max_length=100)
    version = models.PositiveIntegerField()
    model_id = models.CharField(max_length=100)
    body = models.TextField()
    expected_schema = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["key", "version"], name="uniq_prompt_key_version")
        ]

    def __str__(self) -> str:
        return f"{self.key} v{self.version}"


class ExtractionRun(BaseModel):
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="extraction_runs",
    )
    prompt = models.ForeignKey(ExtractionPrompt, on_delete=models.PROTECT, related_name="runs")
    model_id = models.CharField(max_length=100)
    status = models.CharField(
        max_length=32,
        choices=ExtractionRunStatusChoices.choices,
        default=ExtractionRunStatusChoices.RUNNING,
    )
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    error_message = models.TextField(blank=True)
    raw_response_storage_key = models.CharField(max_length=1024, blank=True)

    def __str__(self) -> str:
        return f"ExtractionRun {self.id} ({self.status})"


class ExtractedFact(BaseModel):
    extraction_run = models.ForeignKey(
        ExtractionRun,
        on_delete=models.CASCADE,
        related_name="facts",
    )
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="facts",
    )
    field_schema = models.ForeignKey(FieldSchema, on_delete=models.PROTECT, related_name="facts")
    page_no = models.PositiveIntegerField(null=True, blank=True)
    bbox_json = models.JSONField(default=dict, blank=True)
    value_text = models.TextField(blank=True)
    value_normalized = models.JSONField(default=dict, blank=True)
    confidence = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    status = models.CharField(
        max_length=32,
        choices=ExtractedFactStatusChoices.choices,
        default=ExtractedFactStatusChoices.PENDING,
    )
    reviewer = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_facts",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer_notes = models.TextField(blank=True)
    applied_to_offer_variant = models.ForeignKey(
        "catalog.OfferVariant",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applied_facts",
    )
    superseded_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supersedes_facts",
    )

    class Meta:
        indexes = [
            models.Index(fields=["source_document", "status"]),
            models.Index(fields=["field_schema", "status"]),
            models.Index(fields=["applied_to_offer_variant"]),
        ]

    def __str__(self) -> str:
        return f"{self.field_schema} ({self.status})"


class ReviewTask(BaseModel):
    card = models.ForeignKey(
        "catalog.CreditCard",
        on_delete=models.PROTECT,
        related_name="review_tasks",
    )
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="review_tasks",
    )
    assigned_to = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_review_tasks",
    )
    status = models.CharField(
        max_length=32,
        choices=ReviewTaskStatusChoices.choices,
        default=ReviewTaskStatusChoices.OPEN,
    )
    summary = models.TextField(blank=True)
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"ReviewTask {self.id} ({self.status})"


class ReviewDecision(BaseModel):
    task = models.ForeignKey(ReviewTask, on_delete=models.CASCADE, related_name="decisions")
    extracted_fact = models.ForeignKey(
        ExtractedFact,
        on_delete=models.PROTECT,
        related_name="decisions",
    )
    decision = models.CharField(max_length=32, choices=ReviewDecisionChoices.choices)
    final_value_normalized = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="review_decisions",
    )

    def __str__(self) -> str:
        return f"{self.task} - {self.decision}"
