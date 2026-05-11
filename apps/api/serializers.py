from rest_framework import serializers

from apps.api.models import DataIssueReport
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
from apps.core.enums import ExtractedFactStatusChoices, ReviewDecisionChoices
from apps.crawl.models import CrawlJob, CrawlRun
from apps.extraction.models import ExtractedFact, ExtractionPrompt, ExtractionRun, ReviewTask
from apps.sources.models import BankDataSource, SourceDocument


class BankSummarySerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()


class PublicCardListSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="display_name")
    bank = BankSummarySerializer(read_only=True)
    updated_at = serializers.DateTimeField()

    class Meta:
        model = CreditCard
        fields = ["slug", "name", "bank", "updated_at"]


class FactFieldSerializer(serializers.Serializer):
    path = serializers.CharField(source="field_schema.field_path")
    label = serializers.CharField(source="field_schema.description")
    data_type = serializers.CharField(source="field_schema.data_type")


class FactSourceSerializer(serializers.Serializer):
    document_id = serializers.UUIDField(source="source_document_id")
    url = serializers.CharField(source="source_document.url")
    retrieved_at = serializers.DateTimeField(source="source_document.fetched_at")
    locator = serializers.SerializerMethodField()

    def get_locator(self, obj):
        return {
            "page": obj.page_no,
            "bbox": obj.bbox_json,
        }


class FactReviewSerializer(serializers.Serializer):
    decision = serializers.CharField()


class PublicCardFactSerializer(serializers.ModelSerializer):
    field = FactFieldSerializer(source="*")
    value = serializers.JSONField(source="value_normalized")
    source = FactSourceSerializer(source="*")
    review = serializers.SerializerMethodField()
    confidence = serializers.DecimalField(max_digits=5, decimal_places=4)

    class Meta:
        model = ExtractedFact
        fields = ["field", "value", "value_text", "confidence", "source", "review"]

    def get_review(self, obj):
        return {"decision": obj.latest_decision}


class PublicCardDetailSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="display_name")
    bank = BankSummarySerializer(read_only=True)
    facts = serializers.SerializerMethodField()

    class Meta:
        model = CreditCard
        fields = ["slug", "name", "bank", "facts"]

    def get_facts(self, obj):
        return PublicCardFactSerializer(obj.approved_facts, many=True).data


class PublicBankListSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    official_url = serializers.CharField()
    card_count = serializers.IntegerField()


class PublicCompareResponseSerializer(serializers.Serializer):
    cards = PublicCardDetailSerializer(many=True)


class PublicCardSourcesItemSerializer(serializers.Serializer):
    document_id = serializers.UUIDField()
    url = serializers.CharField()
    retrieved_at = serializers.DateTimeField()
    fact_paths = serializers.ListField(child=serializers.CharField())


class PublicCardSourcesResponseSerializer(serializers.Serializer):
    sources = PublicCardSourcesItemSerializer(many=True)


class PublicCardHistorySourceSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    url = serializers.CharField()


class PublicCardHistoryItemSerializer(serializers.Serializer):
    variant_id = serializers.UUIDField(source="id")
    version = serializers.IntegerField()
    status = serializers.CharField()
    effective_from = serializers.DateField()
    published_at = serializers.DateTimeField(allow_null=True)
    fee_count = serializers.IntegerField()
    source_document = serializers.SerializerMethodField()
    is_stale = serializers.BooleanField()

    def get_source_document(self, obj):
        if obj.primary_source_document is None:
            return None
        return {
            "id": obj.primary_source_document_id,
            "url": obj.primary_source_document.url,
        }


class PublicCardHistoryResponseSerializer(serializers.Serializer):
    history = PublicCardHistoryItemSerializer(many=True)


class RecentChangeCardSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField(source="display_name")


class RecentChangeSourceDocumentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    url = serializers.CharField()


class RecentChangeItemSerializer(serializers.Serializer):
    variant_id = serializers.UUIDField(source="id")
    version = serializers.IntegerField()
    published_at = serializers.DateTimeField()
    card = RecentChangeCardSerializer()
    source_document = RecentChangeSourceDocumentSerializer(source="primary_source_document")


class ObservabilitySummarySerializer(serializers.Serializer):
    stale_cards = serializers.IntegerField()
    stale_source_documents = serializers.IntegerField()
    failed_crawl_jobs = serializers.IntegerField()
    open_data_issues = serializers.IntegerField()
    auto_approved_facts = serializers.IntegerField()
    staleness_threshold_days = serializers.IntegerField()


class CreateDataIssueReportRequestSerializer(serializers.Serializer):
    card_slug = serializers.SlugField()
    field_path = serializers.CharField(required=False, allow_blank=True)
    source_url = serializers.URLField(required=False, allow_blank=True)
    detail = serializers.CharField()
    reporter_email = serializers.EmailField(required=False, allow_blank=True)


class DataIssueReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataIssueReport
        fields = ["id", "card_slug", "field_path", "source_url", "detail", "reporter_email", "status"]


class InternalReviewTaskFactSerializer(serializers.ModelSerializer):
    field_path = serializers.CharField(source="field_schema.field_path")
    value = serializers.JSONField(source="value_normalized")

    class Meta:
        model = ExtractedFact
        fields = ["id", "field_path", "value", "value_text", "status"]


class InternalReviewTaskCardSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    slug = serializers.CharField()
    name = serializers.CharField(source="display_name")


class InternalReviewTaskSerializer(serializers.ModelSerializer):
    card = InternalReviewTaskCardSerializer(read_only=True)
    document_id = serializers.UUIDField(source="source_document_id")
    facts = serializers.SerializerMethodField()

    class Meta:
        model = ReviewTask
        fields = ["id", "card", "document_id", "status", "summary", "facts"]

    def get_facts(self, obj):
        facts = getattr(obj, "pending_facts", None)
        if facts is None:
            facts = getattr(obj.source_document, "pending_facts_cache", None)
        if facts is None:
            facts = ExtractedFact.objects.filter(
                source_document=obj.source_document,
                status=ExtractedFactStatusChoices.PENDING,
            ).select_related("field_schema")
        return InternalReviewTaskFactSerializer(facts, many=True).data


class CreateReviewTaskRequestSerializer(serializers.Serializer):
    document_id = serializers.UUIDField()


class CreateReviewDecisionRequestSerializer(serializers.Serializer):
    fact_id = serializers.UUIDField()
    decision = serializers.ChoiceField(choices=ReviewDecisionChoices.choices)
    reviewer_notes = serializers.CharField(required=False, allow_blank=True)
    final_value_normalized = serializers.JSONField(required=False)

    def validate(self, attrs):
        if (
            attrs["decision"] == ReviewDecisionChoices.EDIT
            and "final_value_normalized" not in attrs
        ):
            raise serializers.ValidationError(
                {"final_value_normalized": "This field is required when decision is EDIT."}
            )
        return attrs


class CreatePublishRequestSerializer(serializers.Serializer):
    fact_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)


class CreateReviewDecisionResponseSerializer(serializers.Serializer):
    decision_id = serializers.UUIDField()
    fact_status = serializers.CharField()
    task_status = serializers.CharField()


class CreateReviewTaskResponseItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    summary = serializers.CharField()


class CreateReviewTaskResponseSerializer(serializers.Serializer):
    tasks = CreateReviewTaskResponseItemSerializer(many=True)


class PublishResponseSerializer(serializers.Serializer):
    variant_id = serializers.UUIDField()
    version = serializers.IntegerField()
    status = serializers.CharField()
    fee_count = serializers.IntegerField()


class InternalVariantListItemSerializer(serializers.ModelSerializer):
    fee_count = serializers.IntegerField()

    class Meta:
        model = OfferVariant
        fields = ["id", "version", "status", "effective_from", "published_at", "fee_count"]


class PrimarySourceDocumentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    url = serializers.CharField()


class InternalVariantFeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Fee
        fields = ["kind", "amount_min", "amount_max", "currency", "frequency", "source_locator"]


class InternalVariantRewardSchemeSerializer(serializers.ModelSerializer):
    class Meta:
        model = RewardScheme
        fields = [
            "kind",
            "base_earn_rate",
            "earn_unit",
            "points_value_bdt",
            "monthly_cap",
            "expiry_months",
            "source_locator",
        ]


class InternalVariantEligibilityRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = EligibilityRule
        fields = [
            "applicant_type",
            "min_monthly_income_bdt",
            "min_age",
            "max_age",
            "residency_requirement",
            "employment_requirement",
            "documents_required",
            "source_locator",
        ]


class InternalVariantLoungeAccessRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoungeAccessRule
        fields = [
            "program_name",
            "geography_scope",
            "visit_count",
            "visit_period",
            "guest_policy",
            "activation_type",
            "activation_threshold_amount",
            "fee_after_limit",
            "currency",
            "source_locator",
        ]


class InternalVariantInterestRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = InterestRate
        fields = [
            "kind",
            "apr_monthly_pct",
            "apr_yearly_pct",
            "min_pct",
            "max_pct",
            "source_locator",
        ]


class InternalVariantBenefitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Benefit
        fields = [
            "kind",
            "title",
            "description",
            "partner",
            "valid_until",
            "terms_url",
            "source_locator",
        ]


class InternalVariantDetailSerializer(serializers.ModelSerializer):
    primary_source_document = PrimarySourceDocumentSerializer(read_only=True)
    fees = InternalVariantFeeSerializer(many=True, read_only=True)
    reward_schemes = InternalVariantRewardSchemeSerializer(many=True, read_only=True)
    eligibility_rules = InternalVariantEligibilityRuleSerializer(many=True, read_only=True)
    lounge_rules = InternalVariantLoungeAccessRuleSerializer(many=True, read_only=True)
    interest_rates = InternalVariantInterestRateSerializer(many=True, read_only=True)
    benefits = InternalVariantBenefitSerializer(many=True, read_only=True)

    class Meta:
        model = OfferVariant
        fields = [
            "id",
            "version",
            "status",
            "effective_from",
            "published_at",
            "primary_source_document",
            "fees",
            "reward_schemes",
            "eligibility_rules",
            "lounge_rules",
            "interest_rates",
            "benefits",
        ]


class IngestFactItemSerializer(serializers.Serializer):
    field_path = serializers.CharField()
    raw_value = serializers.JSONField()
    page_no = serializers.IntegerField(required=False, allow_null=True)
    bbox = serializers.JSONField(required=False, allow_null=True)
    confidence = serializers.DecimalField(
        max_digits=5, decimal_places=4, required=False, allow_null=True
    )


class IngestFactsRequestSerializer(serializers.Serializer):
    facts = IngestFactItemSerializer(many=True, allow_empty=False)


class IngestFactResponseItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    field_path = serializers.CharField()
    status = serializers.CharField()
    value = serializers.JSONField()


class IngestFactsResponseSerializer(serializers.Serializer):
    created = IngestFactResponseItemSerializer(many=True)


class CrawlJobDataSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = BankDataSource
        fields = ["id", "kind", "discovery_url", "strategy_key"]


class CrawlJobSerializer(serializers.ModelSerializer):
    data_source = CrawlJobDataSourceSerializer(read_only=True)

    class Meta:
        model = CrawlJob
        fields = [
            "id",
            "status",
            "attempts",
            "fetcher_name",
            "error_class",
            "error_message",
            "produced_source_document_id",
            "data_source",
        ]


class CrawlRunListItemSerializer(serializers.ModelSerializer):
    stats = serializers.JSONField(source="stats_json")

    class Meta:
        model = CrawlRun
        fields = ["id", "trigger_type", "status", "started_at", "finished_at", "stats"]


class CrawlRunDetailSerializer(serializers.ModelSerializer):
    stats = serializers.JSONField(source="stats_json")
    jobs = CrawlJobSerializer(many=True, read_only=True)

    class Meta:
        model = CrawlRun
        fields = [
            "id",
            "trigger_type",
            "status",
            "started_at",
            "finished_at",
            "stats",
            "jobs",
        ]


class CreateCrawlRunRequestSerializer(serializers.Serializer):
    trigger_type = serializers.CharField()
    data_source_ids = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
        required=False,
    )


class SourceDocumentSummarySerializer(serializers.ModelSerializer):
    extraction_run_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = SourceDocument
        fields = [
            "id",
            "url",
            "final_url",
            "mime",
            "fetch_method",
            "version",
            "byte_size",
            "extraction_run_count",
        ]


class SourceDocumentUploadRequestSerializer(serializers.Serializer):
    bank_id = serializers.UUIDField()
    url = serializers.URLField()
    data_source_id = serializers.UUIDField(required=False, allow_null=True)
    file = serializers.FileField()


class ExtractionPromptSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExtractionPrompt
        fields = ["id", "key", "version"]


class ExtractionRunSummarySerializer(serializers.ModelSerializer):
    prompt = ExtractionPromptSummarySerializer(read_only=True)
    facts_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ExtractionRun
        fields = ["id", "status", "model_id", "prompt", "facts_count"]


class ExtractionRunDetailSerializer(serializers.ModelSerializer):
    prompt = ExtractionPromptSummarySerializer(read_only=True)
    facts_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ExtractionRun
        fields = [
            "id",
            "status",
            "model_id",
            "prompt",
            "facts_count",
            "started_at",
            "finished_at",
            "error_message",
        ]


class CreateExtractionRunRequestSerializer(serializers.Serializer):
    prompt_id = serializers.UUIDField()
    model_id = serializers.CharField()


class DashboardLatestCrawlRunSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()


class DashboardSummarySerializer(serializers.Serializer):
    source_documents_total = serializers.IntegerField()
    extraction_runs_running = serializers.IntegerField()
    review_tasks_open = serializers.IntegerField()
    pending_facts = serializers.IntegerField()
    published_variants = serializers.IntegerField()
    latest_crawl_run = DashboardLatestCrawlRunSerializer(allow_null=True)


class CardAuditCardSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    slug = serializers.CharField()
    name = serializers.CharField(source="display_name")


class CardAuditResponseSerializer(serializers.Serializer):
    card = CardAuditCardSerializer()
    source_documents = SourceDocumentSummarySerializer(many=True)
    extraction_runs = ExtractionRunSummarySerializer(many=True)
    review_tasks = InternalReviewTaskSerializer(many=True)
    variants = InternalVariantListItemSerializer(many=True)
