from django.db import models

from apps.core.models import BaseModel


class DataIssueReport(BaseModel):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        RESOLVED = "RESOLVED", "Resolved"
        DISMISSED = "DISMISSED", "Dismissed"

    card_slug = models.SlugField(max_length=255)
    field_path = models.CharField(max_length=255, blank=True)
    source_url = models.URLField(max_length=2048, blank=True)
    detail = models.TextField()
    reporter_email = models.EmailField(blank=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.OPEN)

    class Meta:
        indexes = [models.Index(fields=["card_slug", "status"]), models.Index(fields=["status"])]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.card_slug} - {self.status}"
