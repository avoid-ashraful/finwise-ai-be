from django.db import models
from django.db.models import Q

from apps.core.enums import (
    ApplicantTypeChoices,
    BenefitKindChoices,
    CapPeriodChoices,
    CardStatusChoices,
    CardTierChoices,
    FeeFrequencyChoices,
    FeeKindChoices,
    InterestRateKindChoices,
    LoungeActivationTypeChoices,
    LoungeGeographyChoices,
    LoungeVisitPeriodChoices,
    NetworkChoices,
    OfferVariantStatusChoices,
    RewardSchemeKindChoices,
)
from apps.core.models import BaseModel


class Bank(BaseModel):
    name = models.CharField(max_length=255, unique=True)
    slug = models.SlugField(max_length=255, unique=True)
    legal_name = models.CharField(max_length=255, blank=True)
    official_url = models.URLField(max_length=1024, blank=True)
    logo_url = models.URLField(max_length=1024, blank=True)
    country_code = models.CharField(max_length=2, default="BD")
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=["is_active"])]
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class CardCategory(BaseModel):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class CreditCard(BaseModel):
    bank = models.ForeignKey(Bank, on_delete=models.PROTECT, related_name="cards")
    category = models.ForeignKey(
        CardCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cards",
    )
    display_name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255)
    network = models.CharField(max_length=32, choices=NetworkChoices.choices)
    tier = models.CharField(max_length=32, choices=CardTierChoices.choices)
    is_islamic = models.BooleanField(default=False)
    is_dual_currency = models.BooleanField(default=False)
    status = models.CharField(
        max_length=32,
        choices=CardStatusChoices.choices,
        default=CardStatusChoices.DRAFT,
    )
    marketing_url = models.URLField(max_length=1024, blank=True)
    application_url = models.URLField(max_length=1024, blank=True)
    launched_on = models.DateField(null=True, blank=True)
    discontinued_on = models.DateField(null=True, blank=True)
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["bank", "slug"], name="uniq_card_bank_slug"),
            models.UniqueConstraint(
                fields=["bank", "display_name"],
                name="uniq_card_bank_display_name",
            ),
        ]
        indexes = [
            models.Index(fields=["bank", "status"]),
            models.Index(fields=["network"]),
            models.Index(fields=["tier"]),
            models.Index(fields=["bank"]),
            models.Index(fields=["status"]),
        ]
        ordering = ["display_name"]

    def __str__(self) -> str:
        return self.display_name


class OfferVariant(BaseModel):
    card = models.ForeignKey(CreditCard, on_delete=models.PROTECT, related_name="variants")
    version = models.PositiveIntegerField()
    status = models.CharField(
        max_length=32,
        choices=OfferVariantStatusChoices.choices,
        default=OfferVariantStatusChoices.DRAFT,
    )
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    supersedes = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="superseded_by_variants",
    )
    primary_source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="primary_for_variants",
    )
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_offer_variants",
    )
    withdrawn_reason = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["card", "version"], name="uniq_variant_card_version"),
            models.UniqueConstraint(
                fields=["card"],
                condition=Q(status=OfferVariantStatusChoices.PUBLISHED),
                name="uniq_one_published_variant_per_card",
            ),
        ]
        indexes = [
            models.Index(fields=["card", "status"]),
            models.Index(fields=["effective_from"]),
        ]
        ordering = ["card", "-version"]

    def __str__(self) -> str:
        return f"{self.card.display_name} v{self.version}"


class Fee(BaseModel):
    offer_variant = models.ForeignKey(OfferVariant, on_delete=models.CASCADE, related_name="fees")
    kind = models.CharField(max_length=32, choices=FeeKindChoices.choices)
    tier_label = models.CharField(max_length=100, blank=True)
    amount_min = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    amount_max = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=8, default="BDT")
    percentage_value = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    frequency = models.CharField(max_length=32, choices=FeeFrequencyChoices.choices)
    is_waivable = models.BooleanField(default=False)
    vat_inclusive = models.BooleanField(null=True, blank=True)
    waiver_terms_text = models.TextField(blank=True)
    notes_verbatim = models.TextField(blank=True)
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="fees",
    )
    source_locator = models.CharField(max_length=255, blank=True)
    extracted_fact = models.ForeignKey(
        "extraction.ExtractedFact",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fee_rows",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["offer_variant", "kind", "tier_label"],
                name="uniq_fee_variant_kind_tier",
            )
        ]
        indexes = [
            models.Index(fields=["kind", "amount_min"]),
            models.Index(fields=["currency"]),
        ]


class InterestRate(BaseModel):
    offer_variant = models.ForeignKey(
        OfferVariant,
        on_delete=models.CASCADE,
        related_name="interest_rates",
    )
    kind = models.CharField(max_length=32, choices=InterestRateKindChoices.choices)
    apr_monthly_pct = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    apr_yearly_pct = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    min_pct = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    max_pct = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    notes_verbatim = models.TextField(blank=True)
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="interest_rates",
    )
    source_locator = models.CharField(max_length=255, blank=True)
    extracted_fact = models.ForeignKey(
        "extraction.ExtractedFact",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="interest_rate_rows",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["offer_variant", "kind"],
                name="uniq_interest_variant_kind",
            )
        ]
        indexes = [models.Index(fields=["kind", "apr_yearly_pct"])]


class RewardScheme(BaseModel):
    offer_variant = models.ForeignKey(
        OfferVariant,
        on_delete=models.CASCADE,
        related_name="reward_schemes",
    )
    kind = models.CharField(max_length=32, choices=RewardSchemeKindChoices.choices)
    base_earn_rate = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    earn_unit = models.CharField(max_length=100, blank=True)
    points_value_bdt = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    monthly_cap = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    expiry_months = models.PositiveIntegerField(null=True, blank=True)
    terms_text = models.TextField(blank=True)
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="reward_schemes",
    )
    source_locator = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["offer_variant", "kind"],
                name="uniq_reward_scheme_variant_kind",
            )
        ]

    def __str__(self) -> str:
        return f"{self.offer_variant} {self.kind}"


class RewardCategory(BaseModel):
    reward_scheme = models.ForeignKey(
        RewardScheme,
        on_delete=models.CASCADE,
        related_name="categories",
    )
    merchant_category = models.CharField(max_length=100)
    multiplier = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    cap_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    cap_period = models.CharField(max_length=32, choices=CapPeriodChoices.choices, blank=True)
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="reward_categories",
    )
    source_locator = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["reward_scheme", "merchant_category"],
                name="uniq_reward_category_scheme_merchant",
            )
        ]

    def __str__(self) -> str:
        return f"{self.reward_scheme} - {self.merchant_category}"


class Benefit(BaseModel):
    offer_variant = models.ForeignKey(
        OfferVariant,
        on_delete=models.CASCADE,
        related_name="benefits",
    )
    kind = models.CharField(max_length=32, choices=BenefitKindChoices.choices)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    partner = models.CharField(max_length=255, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    terms_url = models.URLField(max_length=1024, blank=True)
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="benefits",
    )
    source_locator = models.CharField(max_length=255, blank=True)
    extracted_fact = models.ForeignKey(
        "extraction.ExtractedFact",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="benefit_rows",
    )

    def __str__(self) -> str:
        return self.title


class LoungeAccessRule(BaseModel):
    offer_variant = models.ForeignKey(
        OfferVariant,
        on_delete=models.CASCADE,
        related_name="lounge_rules",
    )
    program_name = models.CharField(max_length=100)
    geography_scope = models.CharField(max_length=32, choices=LoungeGeographyChoices.choices)
    visit_count = models.PositiveIntegerField(null=True, blank=True)
    visit_period = models.CharField(
        max_length=32,
        choices=LoungeVisitPeriodChoices.choices,
        blank=True,
    )
    guest_policy = models.TextField(blank=True)
    activation_type = models.CharField(
        max_length=32,
        choices=LoungeActivationTypeChoices.choices,
        blank=True,
    )
    activation_threshold_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    fee_after_limit = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=8, default="BDT")
    notes_verbatim = models.TextField(blank=True)
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="lounge_rules",
    )
    source_locator = models.CharField(max_length=255, blank=True)
    extracted_fact = models.ForeignKey(
        "extraction.ExtractedFact",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="lounge_rule_rows",
    )

    def __str__(self) -> str:
        return f"{self.offer_variant} - {self.program_name}"


class EligibilityRule(BaseModel):
    offer_variant = models.ForeignKey(
        OfferVariant,
        on_delete=models.CASCADE,
        related_name="eligibility_rules",
    )
    applicant_type = models.CharField(
        max_length=32,
        choices=ApplicantTypeChoices.choices,
    )
    min_monthly_income_bdt = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    min_age = models.PositiveIntegerField(null=True, blank=True)
    max_age = models.PositiveIntegerField(null=True, blank=True)
    residency_requirement = models.TextField(blank=True)
    employment_requirement = models.TextField(blank=True)
    documents_required = models.JSONField(default=list, blank=True)
    source_document = models.ForeignKey(
        "sources.SourceDocument",
        on_delete=models.PROTECT,
        related_name="eligibility_rules",
    )
    source_locator = models.CharField(max_length=255, blank=True)
    extracted_fact = models.ForeignKey(
        "extraction.ExtractedFact",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eligibility_rule_rows",
    )

    def __str__(self) -> str:
        return f"{self.offer_variant} - {self.applicant_type}"
