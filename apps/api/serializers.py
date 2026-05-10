from rest_framework import serializers

from apps.catalog.models import CreditCard
from apps.extraction.models import ExtractedFact


class BankSummarySerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()


class PublicCardListSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="display_name")
    bank = BankSummarySerializer(read_only=True)

    class Meta:
        model = CreditCard
        fields = ["slug", "name", "bank", "updated_at"]


class FieldSummarySerializer(serializers.Serializer):
    path = serializers.CharField(source="field_schema.field_path")
    label = serializers.CharField(source="field_schema.description")
    data_type = serializers.CharField(source="field_schema.data_type")


class FactSourceSerializer(serializers.Serializer):
    document_id = serializers.UUIDField(source="source_document_id")
    url = serializers.URLField(source="source_document.url")
    retrieved_at = serializers.DateTimeField(source="source_document.fetched_at")
    locator = serializers.SerializerMethodField()

    def get_locator(self, obj: ExtractedFact) -> dict:
        return {
            "page": obj.page_no,
            "bbox": obj.bbox_json,
        }


class FactReviewSerializer(serializers.Serializer):
    decision = serializers.CharField(source="latest_decision")


class PublicFactSerializer(serializers.ModelSerializer):
    field = FieldSummarySerializer(source="*")
    value = serializers.JSONField(source="value_normalized")
    source = FactSourceSerializer(source="*")
    review = FactReviewSerializer(source="*")
    confidence = serializers.DecimalField(max_digits=5, decimal_places=4)

    class Meta:
        model = ExtractedFact
        fields = [
            "field",
            "value",
            "value_text",
            "confidence",
            "source",
            "review",
        ]


class PublicCardDetailSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="display_name")
    bank = BankSummarySerializer(read_only=True)
    facts = serializers.SerializerMethodField()

    class Meta:
        model = CreditCard
        fields = ["slug", "name", "bank", "facts"]

    def get_facts(self, obj: CreditCard) -> list[dict]:
        facts = getattr(obj, "approved_facts", [])
        return PublicFactSerializer(facts, many=True).data
