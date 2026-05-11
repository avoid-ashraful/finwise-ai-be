from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models, transaction
from django.db.models import Count, OuterRef, Prefetch, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.models import DataIssueReport
from apps.catalog.models import Bank, CreditCard, OfferVariant
from apps.core.enums import (
    CardStatusChoices,
    CrawlJobStatusChoices,
    ExtractedFactStatusChoices,
    ExtractionRunStatusChoices,
    FetchMethodChoices,
    OfferVariantStatusChoices,
    ReviewDecisionChoices,
    ReviewTaskStatusChoices,
)
from apps.crawl.models import CrawlJob, CrawlRun
from apps.crawl.services import create_crawl_run
from apps.crawl.storage.document_writer import write_source_document
from apps.crawl.tasks import run_crawl_run
from apps.extraction.models import (
    ExtractedFact,
    ExtractionPrompt,
    ExtractionRun,
    FieldSchema,
    ReviewDecision,
    ReviewTask,
)
from apps.extraction.services.fact_persistence import persist_extracted_fact
from apps.extraction.services.publish import publish_variant_from_facts
from apps.extraction.services.review_queue import build_review_tasks
from apps.sources.models import BankDataSource, SourceDocument

from .serializers import (
    CardAuditResponseSerializer,
    CrawlRunDetailSerializer,
    CrawlRunListItemSerializer,
    CreateCrawlRunRequestSerializer,
    CreateDataIssueReportRequestSerializer,
    CreateExtractionRunRequestSerializer,
    CreatePublishRequestSerializer,
    CreateReviewDecisionRequestSerializer,
    CreateReviewDecisionResponseSerializer,
    CreateReviewTaskRequestSerializer,
    CreateReviewTaskResponseSerializer,
    DashboardSummarySerializer,
    DataIssueReportSerializer,
    ExtractionRunDetailSerializer,
    ExtractionRunSummarySerializer,
    IngestFactsRequestSerializer,
    IngestFactsResponseSerializer,
    InternalReviewTaskSerializer,
    InternalVariantDetailSerializer,
    InternalVariantListItemSerializer,
    ObservabilitySummarySerializer,
    PublicBankListSerializer,
    PublicCardDetailSerializer,
    PublicCardHistoryResponseSerializer,
    PublicCardListSerializer,
    PublicCardSourcesResponseSerializer,
    PublicCompareResponseSerializer,
    PublishResponseSerializer,
    RecentChangeItemSerializer,
    SourceDocumentSummarySerializer,
    SourceDocumentUploadRequestSerializer,
)

STALENESS_THRESHOLD_DAYS = 90


class InternalCrawlRunListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return CrawlRun.objects.order_by("-created_at")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CreateCrawlRunRequestSerializer
        return CrawlRunListItemSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        run = create_crawl_run(
            trigger_type=serializer.validated_data["trigger_type"],
            triggered_by=request.user,
            data_source_ids=serializer.validated_data.get("data_source_ids"),
        )
        run_crawl_run.delay(str(run.id))
        run.refresh_from_db()
        response_serializer = CrawlRunDetailSerializer(run)
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class InternalCrawlRunDetailView(generics.RetrieveAPIView):
    serializer_class = CrawlRunDetailSerializer
    permission_classes = [IsAuthenticated]
    lookup_url_kwarg = "run_id"

    def get_queryset(self):
        return CrawlRun.objects.prefetch_related("jobs__data_source").order_by("-created_at")


class InternalSourceDocumentUploadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SourceDocumentUploadRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        bank = get_object_or_404(Bank, id=serializer.validated_data["bank_id"])
        data_source_id = serializer.validated_data.get("data_source_id")
        data_source = None
        if data_source_id:
            data_source = get_object_or_404(BankDataSource, id=data_source_id, bank=bank)

        uploaded_file = serializer.validated_data["file"]
        document = write_source_document(
            bank=bank,
            data_source=data_source,
            url=serializer.validated_data["url"],
            final_url=serializer.validated_data["url"],
            content=uploaded_file.read(),
            fetched_at=timezone.now(),
            fetch_method=FetchMethodChoices.MANUAL_UPLOAD,
            mime=getattr(uploaded_file, "content_type", "application/octet-stream"),
            http_status=None,
        )
        return Response(
            {
                "id": document.id,
                "url": document.url,
                "final_url": document.final_url,
                "mime": document.mime,
                "fetch_method": document.fetch_method,
                "version": document.version,
                "byte_size": document.byte_size,
            },
            status=status.HTTP_201_CREATED,
        )


class InternalSourceDocumentDetailView(generics.RetrieveAPIView):
    serializer_class = SourceDocumentSummarySerializer
    permission_classes = [IsAuthenticated]
    lookup_url_kwarg = "document_id"

    def get_queryset(self):
        return SourceDocument.objects.annotate(
            extraction_run_count=Count("extraction_runs")
        ).order_by("-created_at")


class InternalExtractionRunListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            ExtractionRun.objects.filter(source_document_id=self.kwargs["document_id"])
            .select_related("prompt")
            .annotate(facts_count=Count("facts"))
            .order_by("-created_at")
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CreateExtractionRunRequestSerializer
        return ExtractionRunSummarySerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = get_object_or_404(SourceDocument, id=self.kwargs["document_id"])
        prompt = get_object_or_404(ExtractionPrompt, id=serializer.validated_data["prompt_id"])
        run = ExtractionRun.objects.create(
            source_document=document,
            prompt=prompt,
            model_id=serializer.validated_data["model_id"],
            status=ExtractionRunStatusChoices.RUNNING,
            started_at=timezone.now(),
        )
        response_serializer = ExtractionRunSummarySerializer(
            ExtractionRun.objects.select_related("prompt")
            .annotate(facts_count=Count("facts"))
            .get(id=run.id)
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class InternalExtractionRunDetailView(generics.RetrieveAPIView):
    serializer_class = ExtractionRunDetailSerializer
    permission_classes = [IsAuthenticated]
    lookup_url_kwarg = "run_id"

    def get_queryset(self):
        return ExtractionRun.objects.select_related("prompt").annotate(facts_count=Count("facts"))


class InternalDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        latest_crawl_run = CrawlRun.objects.order_by("-created_at").first()
        payload = {
            "source_documents_total": SourceDocument.objects.count(),
            "extraction_runs_running": ExtractionRun.objects.filter(
                status=ExtractionRunStatusChoices.RUNNING
            ).count(),
            "review_tasks_open": ReviewTask.objects.filter(
                status=ReviewTaskStatusChoices.OPEN
            ).count(),
            "pending_facts": ExtractedFact.objects.filter(
                status=ExtractedFactStatusChoices.PENDING
            ).count(),
            "published_variants": OfferVariant.objects.filter(
                status=OfferVariantStatusChoices.PUBLISHED
            ).count(),
            "latest_crawl_run": (
                {"id": latest_crawl_run.id, "status": latest_crawl_run.status}
                if latest_crawl_run
                else None
            ),
        }
        return Response(DashboardSummarySerializer(payload).data)


class InternalObservabilityView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        stale_before = timezone.now() - timezone.timedelta(days=STALENESS_THRESHOLD_DAYS)
        payload = {
            "stale_cards": CreditCard.objects.filter(last_verified_at__lt=stale_before).count(),
            "stale_source_documents": SourceDocument.objects.filter(last_seen_at__lt=stale_before).count(),
            "failed_crawl_jobs": CrawlJob.objects.filter(status=CrawlJobStatusChoices.FAILED).count(),
            "open_data_issues": DataIssueReport.objects.filter(status=DataIssueReport.Status.OPEN).count(),
            "auto_approved_facts": ExtractedFact.objects.filter(
                status=ExtractedFactStatusChoices.AUTO_APPROVED
            ).count(),
            "staleness_threshold_days": STALENESS_THRESHOLD_DAYS,
        }
        return Response(ObservabilitySummarySerializer(payload).data)


class InternalCardAuditView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, card_id):
        card = get_object_or_404(
            CreditCard.objects.select_related("bank"),
            id=card_id,
        )
        review_tasks = list(
            ReviewTask.objects.filter(card=card)
            .select_related("card", "source_document")
            .order_by("-opened_at")
        )
        source_document_ids = {task.source_document_id for task in review_tasks}
        variant_qs = (
            OfferVariant.objects.filter(card=card)
            .annotate(fee_count=Count("fees"))
            .order_by("-version")
        )
        source_document_ids.update(
            variant.primary_source_document_id
            for variant in variant_qs
            if variant.primary_source_document_id is not None
        )
        source_documents = list(
            SourceDocument.objects.filter(id__in=source_document_ids)
            .annotate(extraction_run_count=Count("extraction_runs"))
            .order_by("-created_at")
        )
        extraction_runs = list(
            ExtractionRun.objects.filter(source_document_id__in=source_document_ids)
            .select_related("prompt")
            .annotate(facts_count=Count("facts"))
            .order_by("-created_at")
        )
        payload = {
            "card": card,
            "source_documents": source_documents,
            "extraction_runs": extraction_runs,
            "review_tasks": review_tasks,
            "variants": list(variant_qs),
        }
        return Response(CardAuditResponseSerializer(payload).data)


class PublicCardListView(generics.ListAPIView):
    serializer_class = PublicCardListSerializer

    def get_queryset(self):
        return (
            CreditCard.objects.filter(status=CardStatusChoices.PUBLISHED)
            .select_related("bank")
            .order_by("display_name")
        )


class PublicBankListView(generics.ListAPIView):
    serializer_class = PublicBankListSerializer

    def get_queryset(self):
        return (
            Bank.objects.filter(is_active=True, cards__status=CardStatusChoices.PUBLISHED)
            .annotate(card_count=Count("cards", filter=models.Q(cards__status=CardStatusChoices.PUBLISHED)))
            .order_by("name")
            .distinct()
        )


class PublicCardDetailView(generics.RetrieveAPIView):
    serializer_class = PublicCardDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return CreditCard.objects.filter(status=CardStatusChoices.PUBLISHED).select_related("bank")

    def get_object(self):
        return _load_public_card_with_approved_facts(super().get_object())


class PublicCompareView(APIView):
    def get(self, request):
        slugs = [slug.strip() for slug in request.query_params.get("cards", "").split(",") if slug.strip()]
        cards = []
        for slug in slugs:
            card = get_object_or_404(
                CreditCard.objects.filter(status=CardStatusChoices.PUBLISHED).select_related("bank"),
                slug=slug,
            )
            cards.append(_load_public_card_with_approved_facts(card))
        return Response(PublicCompareResponseSerializer({"cards": cards}).data)


class PublicCardSourcesView(APIView):
    def get(self, request, slug):
        card = get_object_or_404(
            CreditCard.objects.filter(status=CardStatusChoices.PUBLISHED).select_related("bank"),
            slug=slug,
        )
        card = _load_public_card_with_approved_facts(card)
        grouped_sources = {}
        for fact in card.approved_facts:
            entry = grouped_sources.setdefault(
                str(fact.source_document_id),
                {
                    "document_id": fact.source_document_id,
                    "url": fact.source_document.url,
                    "retrieved_at": fact.source_document.fetched_at,
                    "fact_paths": [],
                },
            )
            entry["fact_paths"].append(fact.field_schema.field_path)
        for entry in grouped_sources.values():
            entry["fact_paths"] = sorted(set(entry["fact_paths"]))
        payload = {"sources": list(grouped_sources.values())}
        return Response(PublicCardSourcesResponseSerializer(payload).data)


class PublicCardHistoryView(APIView):
    def get(self, request, slug):
        card = get_object_or_404(
            CreditCard.objects.filter(status=CardStatusChoices.PUBLISHED).select_related("bank"),
            slug=slug,
        )
        stale_before = timezone.now() - timezone.timedelta(days=STALENESS_THRESHOLD_DAYS)
        history = []
        for variant in (
            OfferVariant.objects.filter(card=card)
            .select_related("primary_source_document")
            .annotate(fee_count=Count("fees"))
            .order_by("-version")
        ):
            last_seen_at = getattr(variant.primary_source_document, "last_seen_at", None)
            variant.is_stale = last_seen_at is None or last_seen_at < stale_before
            history.append(variant)
        return Response(PublicCardHistoryResponseSerializer({"history": history}).data)


class PublicRecentChangesView(generics.ListAPIView):
    serializer_class = RecentChangeItemSerializer

    def get_queryset(self):
        return (
            OfferVariant.objects.filter(status=OfferVariantStatusChoices.PUBLISHED, published_at__isnull=False)
            .select_related("card", "primary_source_document")
            .order_by("-published_at", "-version")[:20]
        )


class PublicDataIssueReportView(APIView):
    def post(self, request):
        serializer = CreateDataIssueReportRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        get_object_or_404(CreditCard, slug=serializer.validated_data["card_slug"])
        issue = DataIssueReport.objects.create(**serializer.validated_data)
        return Response(DataIssueReportSerializer(issue).data, status=status.HTTP_201_CREATED)


def _load_public_card_with_approved_facts(card: CreditCard) -> CreditCard:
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
                run.status = ExtractionRunStatusChoices.SUCCEEDED
                run.finished_at = timezone.now()
                run.error_message = ""
                run.save(update_fields=["status", "finished_at", "error_message", "updated_at"])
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
