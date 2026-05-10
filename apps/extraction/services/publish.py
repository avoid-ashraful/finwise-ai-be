from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import (
    Benefit,
    EligibilityRule,
    Fee,
    InterestRate,
    LoungeAccessRule,
    OfferVariant,
    RewardScheme,
)
from apps.core.enums import (
    ApplicantTypeChoices,
    BenefitKindChoices,
    ExtractedFactStatusChoices,
    FeeFrequencyChoices,
    FeeKindChoices,
    InterestRateKindChoices,
    LoungeGeographyChoices,
    OfferVariantStatusChoices,
    RewardSchemeKindChoices,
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
REWARD_SCHEME_FIELD_MAPPING = {
    "rewards.cashback.base_rate": {"kind": RewardSchemeKindChoices.CASHBACK},
    "rewards.points.base_rate": {"kind": RewardSchemeKindChoices.POINTS},
    "rewards.miles.base_rate": {"kind": RewardSchemeKindChoices.MILES},
}
ELIGIBILITY_FIELD_MAPPING = {
    "eligibility.salaried.min_monthly_income": {
        "applicant_type": ApplicantTypeChoices.SALARIED,
    },
    "eligibility.self_employed.min_monthly_income": {
        "applicant_type": ApplicantTypeChoices.SELF_EMPLOYED,
    },
    "eligibility.business_owner.min_monthly_income": {
        "applicant_type": ApplicantTypeChoices.BUSINESS_OWNER,
    },
}
LOUNGE_ACCESS_FIELD_MAPPING = {
    "lounge.domestic.visit_count": {
        "geography_scope": LoungeGeographyChoices.DOMESTIC,
    },
    "lounge.international.visit_count": {
        "geography_scope": LoungeGeographyChoices.INTERNATIONAL,
    },
}
INTEREST_RATE_FIELD_MAPPING = {
    "interest_rates.purchase.apr_yearly": {
        "kind": InterestRateKindChoices.PURCHASE,
    },
    "interest_rates.cash_advance.apr_yearly": {
        "kind": InterestRateKindChoices.CASH_ADVANCE,
    },
    "interest_rates.foreign.apr_yearly": {
        "kind": InterestRateKindChoices.FOREIGN,
    },
    "interest_rates.balance_transfer.apr_yearly": {
        "kind": InterestRateKindChoices.BALANCE_TRANSFER,
    },
    "interest_rates.installment.apr_yearly": {
        "kind": InterestRateKindChoices.INSTALLMENT,
    },
}
BENEFIT_FIELD_MAPPING = {
    "benefits.concierge": {"kind": BenefitKindChoices.CONCIERGE},
    "benefits.insurance": {"kind": BenefitKindChoices.INSURANCE},
    "benefits.buy1get1": {"kind": BenefitKindChoices.BUY1GET1},
    "benefits.fuel": {"kind": BenefitKindChoices.FUEL},
    "benefits.golf": {"kind": BenefitKindChoices.GOLF},
    "benefits.discount": {"kind": BenefitKindChoices.DISCOUNT},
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
        if fact.field_schema.field_path not in {
            *FEE_FIELD_MAPPING,
            *REWARD_SCHEME_FIELD_MAPPING,
            *ELIGIBILITY_FIELD_MAPPING,
            *LOUNGE_ACCESS_FIELD_MAPPING,
            *INTEREST_RATE_FIELD_MAPPING,
            *BENEFIT_FIELD_MAPPING,
        }:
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
        _apply_fact_to_variant(offer_variant=variant, fact=fact)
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
        source_locator=_build_source_locator(fact),
    )


def _apply_fact_to_variant(*, offer_variant, fact):
    if fact.field_schema.field_path in FEE_FIELD_MAPPING:
        _create_fee_from_fact(offer_variant=offer_variant, fact=fact)
        return
    if fact.field_schema.field_path in REWARD_SCHEME_FIELD_MAPPING:
        _upsert_reward_scheme_from_fact(offer_variant=offer_variant, fact=fact)
        return
    if fact.field_schema.field_path in ELIGIBILITY_FIELD_MAPPING:
        _upsert_eligibility_rule_from_fact(offer_variant=offer_variant, fact=fact)
        return
    if fact.field_schema.field_path in LOUNGE_ACCESS_FIELD_MAPPING:
        _upsert_lounge_access_rule_from_fact(offer_variant=offer_variant, fact=fact)
        return
    if fact.field_schema.field_path in INTEREST_RATE_FIELD_MAPPING:
        _upsert_interest_rate_from_fact(offer_variant=offer_variant, fact=fact)
        return
    if fact.field_schema.field_path in BENEFIT_FIELD_MAPPING:
        _create_benefit_from_fact(offer_variant=offer_variant, fact=fact)
        return
    raise ValidationError(
        f"Unsupported fact field for publishing: {fact.field_schema.field_path}"
    )


def _upsert_reward_scheme_from_fact(*, offer_variant, fact):
    mapping = REWARD_SCHEME_FIELD_MAPPING[fact.field_schema.field_path]
    normalized_value = fact.value_normalized
    RewardScheme.objects.update_or_create(
        offer_variant=offer_variant,
        kind=mapping["kind"],
        defaults={
            "base_earn_rate": Decimal(str(normalized_value["value"])),
            "earn_unit": normalized_value.get("unit", ""),
            "source_document": fact.source_document,
            "source_locator": _build_source_locator(fact),
        },
    )


def _upsert_eligibility_rule_from_fact(*, offer_variant, fact):
    mapping = ELIGIBILITY_FIELD_MAPPING[fact.field_schema.field_path]
    normalized_value = fact.value_normalized
    EligibilityRule.objects.update_or_create(
        offer_variant=offer_variant,
        applicant_type=mapping["applicant_type"],
        defaults={
            "min_monthly_income_bdt": Decimal(str(normalized_value["value"])),
            "source_document": fact.source_document,
            "source_locator": _build_source_locator(fact),
            "extracted_fact": fact,
        },
    )


def _upsert_lounge_access_rule_from_fact(*, offer_variant, fact):
    mapping = LOUNGE_ACCESS_FIELD_MAPPING[fact.field_schema.field_path]
    normalized_value = fact.value_normalized
    LoungeAccessRule.objects.update_or_create(
        offer_variant=offer_variant,
        geography_scope=mapping["geography_scope"],
        defaults={
            "program_name": normalized_value.get("program", "General lounge access"),
            "visit_count": normalized_value.get("value"),
            "visit_period": normalized_value.get("period", ""),
            "source_document": fact.source_document,
            "source_locator": _build_source_locator(fact),
            "extracted_fact": fact,
        },
    )


def _upsert_interest_rate_from_fact(*, offer_variant, fact):
    mapping = INTEREST_RATE_FIELD_MAPPING[fact.field_schema.field_path]
    normalized_value = fact.value_normalized
    InterestRate.objects.update_or_create(
        offer_variant=offer_variant,
        kind=mapping["kind"],
        defaults={
            "apr_yearly_pct": Decimal(str(normalized_value["value"])),
            "source_document": fact.source_document,
            "source_locator": _build_source_locator(fact),
            "extracted_fact": fact,
        },
    )


def _create_benefit_from_fact(*, offer_variant, fact):
    mapping = BENEFIT_FIELD_MAPPING[fact.field_schema.field_path]
    normalized_value = fact.value_normalized
    Benefit.objects.create(
        offer_variant=offer_variant,
        kind=mapping["kind"],
        title=normalized_value.get("title") or fact.field_schema.description,
        description=normalized_value.get("description", ""),
        partner=normalized_value.get("partner", ""),
        source_document=fact.source_document,
        source_locator=_build_source_locator(fact),
        extracted_fact=fact,
    )


def _build_source_locator(fact):
    if fact.page_no is None:
        return ""
    return f"page={fact.page_no}"
