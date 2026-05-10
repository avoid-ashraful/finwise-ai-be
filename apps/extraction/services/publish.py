from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Fee, OfferVariant
from apps.core.enums import (
    ExtractedFactStatusChoices,
    FeeFrequencyChoices,
    FeeKindChoices,
    OfferVariantStatusChoices,
)
from apps.extraction.models import ExtractedFact

PUBLISHABLE_FACT_STATUSES = {
    ExtractedFactStatusChoices.APPROVED,
    ExtractedFactStatusChoices.AUTO_APPROVED,
}
FEE_FIELD_MAPPING = {
    "fees.annual": {
        "kind": FeeKindChoices.ANNUAL,
        "frequency": FeeFrequencyChoices.PER_YEAR,
    },
    "fees.joining": {
        "kind": FeeKindChoices.JOINING,
        "frequency": FeeFrequencyChoices.ONE_TIME,
    },
}


@transaction.atomic
def publish_variant_from_facts(card_id, fact_ids, user):
    facts = list(
        ExtractedFact.objects.filter(id__in=fact_ids)
        .select_related("field_schema", "source_document")
        .order_by("field_schema__field_path")
    )
    if len(facts) != len(fact_ids):
        raise ValidationError("All facts must exist before publishing.")

    for fact in facts:
        if fact.status not in PUBLISHABLE_FACT_STATUSES:
            raise ValidationError("All facts must be publishable before publishing.")
        if fact.field_schema.field_path not in FEE_FIELD_MAPPING:
            raise ValidationError(
                f"Unsupported fact field for publishing: {fact.field_schema.field_path}"
            )

    latest_variant = (
        OfferVariant.objects.filter(card_id=card_id)
        .select_related("primary_source_document")
        .order_by("-version")
        .first()
    )
    previous_published_variant = OfferVariant.objects.filter(
        card_id=card_id,
        status=OfferVariantStatusChoices.PUBLISHED,
    ).first()
    if previous_published_variant is not None:
        previous_published_variant.status = OfferVariantStatusChoices.SUPERSEDED
        previous_published_variant.save(update_fields=["status", "updated_at"])

    next_version = 1 if latest_variant is None else latest_variant.version + 1
    primary_source_document = facts[0].source_document if facts else None
    variant = OfferVariant.objects.create(
        card_id=card_id,
        version=next_version,
        status=OfferVariantStatusChoices.PUBLISHED,
        effective_from=timezone.now().date(),
        supersedes=previous_published_variant,
        primary_source_document=primary_source_document,
        published_at=timezone.now(),
        published_by=user,
    )

    for fact in facts:
        _create_fee_from_fact(offer_variant=variant, fact=fact)
        fact.applied_to_offer_variant = variant
        fact.save(update_fields=["applied_to_offer_variant", "updated_at"])

    return variant


def _create_fee_from_fact(*, offer_variant, fact):
    mapping = FEE_FIELD_MAPPING[fact.field_schema.field_path]
    normalized_value = fact.value_normalized
    amount = Decimal(str(normalized_value["value"]))
    Fee.objects.create(
        offer_variant=offer_variant,
        kind=mapping["kind"],
        amount_min=amount,
        amount_max=amount,
        currency=normalized_value.get("currency", "BDT"),
        frequency=mapping["frequency"],
        source_document=fact.source_document,
        extracted_fact=fact,
    )
