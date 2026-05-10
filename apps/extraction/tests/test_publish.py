from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.factories import UserFactory
from apps.catalog.factories import BankFactory
from apps.catalog.models import (
    Benefit,
    CreditCard,
    EligibilityRule,
    Fee,
    InterestRate,
    LoungeAccessRule,
    OfferVariant,
    RewardScheme,
)
from apps.core.enums import (
    CardStatusChoices,
    ExtractedFactStatusChoices,
    ExtractionRunStatusChoices,
    FieldDataTypeChoices,
    NetworkChoices,
    OfferVariantStatusChoices,
)
from apps.extraction.models import ExtractedFact, ExtractionPrompt, ExtractionRun, FieldSchema
from apps.extraction.services.publish import publish_variant_from_facts
from apps.sources.factories import SourceDocumentFactory


@pytest.mark.django_db
class TestPublishVariantFromFacts:
    def setup_method(self):
        self.bank = BankFactory()
        self.card = CreditCard.objects.create(
            bank=self.bank,
            slug="visa-platinum",
            display_name="Visa Platinum",
            network=NetworkChoices.VISA,
            tier="PLATINUM",
            status=CardStatusChoices.PUBLISHED,
        )
        self.document = SourceDocumentFactory(bank=self.bank)
        self.prompt = ExtractionPrompt.objects.create(
            key="card-facts",
            version=1,
            model_id="claude-4",
            body="extract facts",
        )
        self.run = ExtractionRun.objects.create(
            source_document=self.document,
            prompt=self.prompt,
            model_id="claude-4",
            status=ExtractionRunStatusChoices.SUCCEEDED,
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )
        self.user = UserFactory()

    def _create_fact(
        self,
        *,
        field_path: str,
        amount: str = "1.00",
        value_normalized=None,
        status=ExtractedFactStatusChoices.APPROVED,
    ):
        schema, _ = FieldSchema.objects.get_or_create(
            field_path=field_path,
            defaults={
                "data_type": FieldDataTypeChoices.JSON,
                "validator_key": "",
                "description": field_path,
            },
        )
        return ExtractedFact.objects.create(
            extraction_run=self.run,
            source_document=self.document,
            field_schema=schema,
            value_text=amount,
            value_normalized=value_normalized or {"value": amount, "currency": "BDT"},
            confidence=Decimal("0.9800"),
            status=status,
        )

    def test_creates_first_published_variant_and_fee_rows(self):
        annual_fee_fact = self._create_fact(field_path="fees.annual", amount="5000.00")
        joining_fee_fact = self._create_fact(field_path="fees.joining", amount="1000.00")

        variant = publish_variant_from_facts(
            card_id=self.card.id,
            fact_ids=[annual_fee_fact.id, joining_fee_fact.id],
            user=self.user,
        )

        assert variant.card == self.card
        assert variant.version == 1
        assert variant.status == OfferVariantStatusChoices.PUBLISHED
        assert variant.primary_source_document == self.document
        assert variant.published_by == self.user
        assert variant.supersedes is None
        assert OfferVariant.objects.count() == 1
        assert Fee.objects.filter(offer_variant=variant).count() == 2
        annual_fee = Fee.objects.get(offer_variant=variant, kind="ANNUAL")
        joining_fee = Fee.objects.get(offer_variant=variant, kind="JOINING")
        assert annual_fee.amount_min == Decimal("5000.00")
        assert annual_fee.currency == "BDT"
        assert joining_fee.amount_min == Decimal("1000.00")
        annual_fee_fact.refresh_from_db()
        joining_fee_fact.refresh_from_db()
        assert annual_fee_fact.applied_to_offer_variant == variant
        assert joining_fee_fact.applied_to_offer_variant == variant

    def test_supersedes_existing_published_variant_and_increments_version(self):
        previous_variant = OfferVariant.objects.create(
            card=self.card,
            version=1,
            status=OfferVariantStatusChoices.PUBLISHED,
            effective_from=timezone.now().date(),
            primary_source_document=self.document,
            published_at=timezone.now(),
            published_by=self.user,
        )
        fact = self._create_fact(field_path="fees.annual", amount="5500.00")

        variant = publish_variant_from_facts(
            card_id=self.card.id,
            fact_ids=[fact.id],
            user=self.user,
        )

        previous_variant.refresh_from_db()
        assert variant.version == 2
        assert variant.supersedes == previous_variant
        assert previous_variant.status == OfferVariantStatusChoices.SUPERSEDED

    def test_rejects_non_publishable_fact_statuses(self):
        pending_fact = self._create_fact(
            field_path="fees.annual",
            amount="5000.00",
            status=ExtractedFactStatusChoices.PENDING,
        )

        with pytest.raises(ValidationError, match="publishable"):
            publish_variant_from_facts(
                card_id=self.card.id,
                fact_ids=[pending_fact.id],
                user=self.user,
            )

        assert OfferVariant.objects.count() == 0
        assert Fee.objects.count() == 0

    def test_rejects_unsupported_fact_field_paths(self):
        unsupported_fact = self._create_fact(
            field_path="rewards.cashback.monthly_cap",
            amount="10000.00",
        )

        with pytest.raises(ValidationError, match="Unsupported fact field"):
            publish_variant_from_facts(
                card_id=self.card.id,
                fact_ids=[unsupported_fact.id],
                user=self.user,
            )

        assert OfferVariant.objects.count() == 0
        assert Fee.objects.count() == 0

    def test_publishes_reward_scheme_rows_from_reward_facts(self):
        cashback_fact = self._create_fact(
            field_path="rewards.cashback.base_rate",
            amount="5.00",
            value_normalized={"value": "5.00", "unit": "% per spend"},
        )
        points_fact = self._create_fact(
            field_path="rewards.points.base_rate",
            amount="1.50",
            value_normalized={"value": "1.50", "unit": "points per 100 BDT"},
        )

        variant = publish_variant_from_facts(
            card_id=self.card.id,
            fact_ids=[cashback_fact.id, points_fact.id],
            user=self.user,
        )

        cashback_scheme = RewardScheme.objects.get(
            offer_variant=variant,
            kind="CASHBACK",
        )
        points_scheme = RewardScheme.objects.get(
            offer_variant=variant,
            kind="POINTS",
        )
        assert cashback_scheme.base_earn_rate == Decimal("5.0000")
        assert cashback_scheme.earn_unit == "% per spend"
        assert points_scheme.base_earn_rate == Decimal("1.5000")
        assert points_scheme.earn_unit == "points per 100 BDT"

    def test_publishes_eligibility_rules_from_income_facts(self):
        salaried_fact = self._create_fact(
            field_path="eligibility.salaried.min_monthly_income",
            amount="60000.00",
            value_normalized={"value": "60000.00"},
        )
        business_owner_fact = self._create_fact(
            field_path="eligibility.business_owner.min_monthly_income",
            amount="120000.00",
            value_normalized={"value": "120000.00"},
        )

        variant = publish_variant_from_facts(
            card_id=self.card.id,
            fact_ids=[salaried_fact.id, business_owner_fact.id],
            user=self.user,
        )

        salaried_rule = EligibilityRule.objects.get(
            offer_variant=variant,
            applicant_type="SALARIED",
        )
        business_owner_rule = EligibilityRule.objects.get(
            offer_variant=variant,
            applicant_type="BUSINESS_OWNER",
        )
        assert salaried_rule.min_monthly_income_bdt == Decimal("60000.00")
        assert business_owner_rule.min_monthly_income_bdt == Decimal("120000.00")

    def test_publishes_lounge_access_rules_from_visit_facts(self):
        domestic_fact = self._create_fact(
            field_path="lounge.domestic.visit_count",
            amount="8",
            value_normalized={
                "value": 8,
                "period": "PER_YEAR",
                "program": "EBL LoungeKey",
            },
        )
        international_fact = self._create_fact(
            field_path="lounge.international.visit_count",
            amount="4",
            value_normalized={
                "value": 4,
                "period": "PER_QUARTER",
                "program": "Priority Pass",
            },
        )

        variant = publish_variant_from_facts(
            card_id=self.card.id,
            fact_ids=[domestic_fact.id, international_fact.id],
            user=self.user,
        )

        domestic_rule = LoungeAccessRule.objects.get(
            offer_variant=variant,
            geography_scope="DOMESTIC",
        )
        international_rule = LoungeAccessRule.objects.get(
            offer_variant=variant,
            geography_scope="INTERNATIONAL",
        )
        assert domestic_rule.program_name == "EBL LoungeKey"
        assert domestic_rule.visit_count == 8
        assert domestic_rule.visit_period == "PER_YEAR"
        assert international_rule.program_name == "Priority Pass"
        assert international_rule.visit_count == 4
        assert international_rule.visit_period == "PER_QUARTER"

    def test_publishes_interest_rates_from_apr_facts(self):
        purchase_fact = self._create_fact(
            field_path="interest_rates.purchase.apr_yearly",
            amount="36.00",
            value_normalized={"value": "36.00"},
        )
        cash_advance_fact = self._create_fact(
            field_path="interest_rates.cash_advance.apr_yearly",
            amount="38.50",
            value_normalized={"value": "38.50"},
        )

        variant = publish_variant_from_facts(
            card_id=self.card.id,
            fact_ids=[purchase_fact.id, cash_advance_fact.id],
            user=self.user,
        )

        purchase_rate = InterestRate.objects.get(
            offer_variant=variant,
            kind="PURCHASE",
        )
        cash_advance_rate = InterestRate.objects.get(
            offer_variant=variant,
            kind="CASH_ADVANCE",
        )
        assert purchase_rate.apr_yearly_pct == Decimal("36.0000")
        assert cash_advance_rate.apr_yearly_pct == Decimal("38.5000")

    def test_publishes_benefit_rows_from_benefit_facts(self):
        concierge_fact = self._create_fact(
            field_path="benefits.concierge",
            amount="1.00",
            value_normalized={
                "title": "24/7 Concierge",
                "description": "Travel and dining assistance",
            },
        )
        discount_fact = self._create_fact(
            field_path="benefits.discount",
            amount="1.00",
            value_normalized={
                "title": "Dining Discount",
                "partner": "Bistro 42",
                "description": "Up to 15% off on meals",
            },
        )

        variant = publish_variant_from_facts(
            card_id=self.card.id,
            fact_ids=[concierge_fact.id, discount_fact.id],
            user=self.user,
        )

        concierge_benefit = Benefit.objects.get(
            offer_variant=variant,
            kind="CONCIERGE",
        )
        discount_benefit = Benefit.objects.get(
            offer_variant=variant,
            kind="DISCOUNT",
        )
        assert concierge_benefit.title == "24/7 Concierge"
        assert concierge_benefit.description == "Travel and dining assistance"
        assert discount_benefit.title == "Dining Discount"
        assert discount_benefit.partner == "Bistro 42"
