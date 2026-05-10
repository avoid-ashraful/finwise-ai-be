from rest_framework import serializers

from apps.catalog.models import CreditCard, Fee, OfferVariant
from apps.core.enums import ExtractedFactStatusChoices, ReviewDecisionChoices
from apps.extraction.models import ExtractedFact, ReviewTask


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


class InternalVariantDetailSerializer(serializers.ModelSerializer):
    primary_source_document = PrimarySourceDocumentSerializer(read_only=True)
    fees = InternalVariantFeeSerializer(many=True, read_only=True)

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
