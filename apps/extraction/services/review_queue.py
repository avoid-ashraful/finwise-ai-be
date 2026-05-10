from django.utils import timezone

from apps.core.enums import ExtractedFactStatusChoices, ReviewTaskStatusChoices
from apps.extraction.models import ExtractedFact, ReviewTask


def build_review_tasks(*, card_id, document_id):
    existing_task = ReviewTask.objects.filter(
        card_id=card_id,
        source_document_id=document_id,
        status=ReviewTaskStatusChoices.OPEN,
    ).first()
    if existing_task is not None:
        return [existing_task]

    pending_facts = list(
        ExtractedFact.objects.filter(
            source_document_id=document_id,
            status=ExtractedFactStatusChoices.PENDING,
        )
        .select_related("field_schema")
        .order_by("field_schema__field_path")
    )
    if not pending_facts:
        return []

    field_paths = ", ".join(fact.field_schema.field_path for fact in pending_facts)
    task = ReviewTask.objects.create(
        card_id=card_id,
        source_document_id=document_id,
        status=ReviewTaskStatusChoices.OPEN,
        summary=f"Review {len(pending_facts)} pending facts: {field_paths}",
        opened_at=timezone.now(),
    )
    return [task]
