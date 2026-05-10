from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, OuterRef, Prefetch, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import CreditCard, OfferVariant
from apps.core.enums import (
    CardStatusChoices,
    ExtractedFactStatusChoices,
    ReviewDecisionChoices,
    ReviewTaskStatusChoices,
)
from apps.extraction.models import (
    ExtractedFact,
    ExtractionRun,
    FieldSchema,
    ReviewDecision,
    ReviewTask,
)
from apps.extraction.services.fact_persistence import persist_extracted_fact
from apps.extraction.services.publish import publish_variant_from_facts
from apps.extraction.services.review_queue import build_review_tasks

from .serializers import (
    CreatePublishRequestSerializer,
    CreateReviewDecisionRequestSerializer,
    CreateReviewDecisionResponseSerializer,
    CreateReviewTaskRequestSerializer,
    CreateReviewTaskResponseSerializer,
    IngestFactsRequestSerializer,
    IngestFactsResponseSerializer,
    InternalReviewTaskSerializer,
    InternalVariantDetailSerializer,
    InternalVariantListItemSerializer,
    PublicCardDetailSerializer,
    PublicCardListSerializer,
    PublishResponseSerializer,
)


class PublicCardListView(generics.ListAPIView):
    serializer_class = PublicCardListSerializer

    def get_queryset(self):
        return (
            CreditCard.objects.filter(status=CardStatusChoices.PUBLISHED)
            .select_related("bank")
            .order_by("display_name")
        )


class PublicCardDetailView(generics.RetrieveAPIView):
    serializer_class = PublicCardDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return CreditCard.objects.filter(status=CardStatusChoices.PUBLISHED).select_related("bank")

    def get_object(self):
        card = super().get_object()
        latest_decision = ReviewDecision.objects.filter(
            extracted_fact=OuterRef("pk"),
            task__card=card,
        ).order_by("-created_at")
        card.approved_facts = list(
            ExtractedFact.objects.annotate(
                latest_decision=Subquery(latest_decision.values("decision")[:1])
            )
            .filter(latest_decision=ReviewDecisionChoices.APPROVE)
            .select_related("field_schema", "source_document")
            .order_by("field_schema__field_path", "created_at")
        )
        return card


class InternalReviewTaskListView(generics.ListAPIView):
    serializer_class = InternalReviewTaskSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        pending_facts = Prefetch(
            "source_document__facts",
            queryset=(
                ExtractedFact.objects.filter(status=ExtractedFactStatusChoices.PENDING)
                .select_related("field_schema")
                .order_by("field_schema__field_path", "created_at")
            ),
            to_attr="pending_facts_cache",
        )
        return (
            ReviewTask.objects.filter(status=ReviewTaskStatusChoices.OPEN)
            .select_related("card", "source_document")
            .prefetch_related(pending_facts)
            .order_by("opened_at")
        )


class InternalReviewTaskCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, card_id):
        serializer = CreateReviewTaskRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tasks = build_review_tasks(
            card_id=card_id,
            document_id=serializer.validated_data["document_id"],
        )
        response_serializer = CreateReviewTaskResponseSerializer(
            {
                "tasks": [
                    {"id": task.id, "status": task.status, "summary": task.summary}
                    for task in tasks
                ]
            }
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class InternalReviewDecisionCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, task_id):
        serializer = CreateReviewDecisionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        task = get_object_or_404(ReviewTask, id=task_id, status=ReviewTaskStatusChoices.OPEN)
        fact = get_object_or_404(
            ExtractedFact,
            id=serializer.validated_data["fact_id"],
            source_document=task.source_document,
            status=ExtractedFactStatusChoices.PENDING,
        )
        decision_value = serializer.validated_data["decision"]
        final_value_normalized = serializer.validated_data.get("final_value_normalized", {})

        with transaction.atomic():
            if decision_value == ReviewDecisionChoices.EDIT:
                fact.value_normalized = final_value_normalized

            fact.status = _fact_status_for_decision(decision_value)
            fact.reviewer = request.user
            fact.reviewed_at = timezone.now()
            if "reviewer_notes" in serializer.validated_data:
                fact.reviewer_notes = serializer.validated_data["reviewer_notes"]
            fact.save(
                update_fields=[
                    "value_normalized",
                    "status",
                    "reviewer",
                    "reviewed_at",
                    "reviewer_notes",
                    "updated_at",
                ]
            )

            decision = ReviewDecision.objects.create(
                task=task,
                extracted_fact=fact,
                decision=decision_value,
                final_value_normalized=(
                    final_value_normalized if decision_value == ReviewDecisionChoices.EDIT else {}
                ),
                created_by=request.user,
            )

            has_pending = ExtractedFact.objects.filter(
                source_document=task.source_document,
                status=ExtractedFactStatusChoices.PENDING,
            ).exists()
            if not has_pending:
                task.status = ReviewTaskStatusChoices.DONE
                task.closed_at = timezone.now()
                task.save(update_fields=["status", "closed_at", "updated_at"])

        response_serializer = CreateReviewDecisionResponseSerializer(
            {
                "decision_id": decision.id,
                "fact_status": fact.status,
                "task_status": task.status,
            }
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class InternalPublishView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, card_id):
        serializer = CreatePublishRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        variant = publish_variant_from_facts(
            card_id=card_id,
            fact_ids=serializer.validated_data["fact_ids"],
            user=request.user,
        )
        response_serializer = PublishResponseSerializer(
            {
                "variant_id": variant.id,
                "version": variant.version,
                "status": variant.status,
                "fee_count": variant.fees.count(),
            }
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class InternalVariantListView(generics.ListAPIView):
    serializer_class = InternalVariantListItemSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            OfferVariant.objects.filter(card_id=self.kwargs["card_id"])
            .annotate(fee_count=Count("fees"))
            .order_by("-version")
        )


class InternalVariantDetailView(generics.RetrieveAPIView):
    serializer_class = InternalVariantDetailSerializer
    permission_classes = [IsAuthenticated]
    lookup_url_kwarg = "variant_id"

    def get_queryset(self):
        return (
            OfferVariant.objects.filter(card_id=self.kwargs["card_id"])
            .select_related("primary_source_document")
            .prefetch_related("fees")
        )


class InternalExtractionFactIngestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, run_id):
        serializer = IngestFactsRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        run = get_object_or_404(ExtractionRun, id=run_id)

        try:
            with transaction.atomic():
                created = [
                    persist_extracted_fact(
                        run=run,
                        field_path=item["field_path"],
                        raw_value=item["raw_value"],
                        page_no=item.get("page_no"),
                        bbox=item.get("bbox"),
                        confidence=item.get("confidence"),
                    )
                    for item in serializer.validated_data["facts"]
                ]
        except (DjangoValidationError, FieldSchema.DoesNotExist) as exc:
            raise serializers.ValidationError({"detail": str(exc)}) from exc

        response_serializer = IngestFactsResponseSerializer(
            {
                "created": [
                    {
                        "id": fact.id,
                        "field_path": fact.field_schema.field_path,
                        "status": fact.status,
                        "value": fact.value_normalized,
                    }
                    for fact in created
                ]
            }
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


def _fact_status_for_decision(decision_value):
    if decision_value == ReviewDecisionChoices.REJECT:
        return ExtractedFactStatusChoices.REJECTED
    return ExtractedFactStatusChoices.APPROVED
