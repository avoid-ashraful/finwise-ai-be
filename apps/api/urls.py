from django.urls import path

from .views import (
    InternalCardAuditView,
    InternalCrawlRunDetailView,
    InternalCrawlRunListView,
    InternalDashboardView,
    InternalObservabilityView,
    InternalExtractionFactIngestView,
    InternalExtractionRunDetailView,
    InternalExtractionRunListCreateView,
    InternalPublishView,
    InternalReviewDecisionCreateView,
    InternalReviewTaskCreateView,
    InternalReviewTaskListView,
    InternalSourceDocumentDetailView,
    InternalSourceDocumentUploadView,
    InternalVariantDetailView,
    InternalVariantListView,
    PublicBankListView,
    PublicCardDetailView,
    PublicCardHistoryView,
    PublicCardListView,
    PublicCardSourcesView,
    PublicCompareView,
    PublicDataIssueReportView,
    PublicRecentChangesView,
)

app_name = "api"

urlpatterns = [
    path("v1/banks/", PublicBankListView.as_view(), name="bank-list"),
    path("v1/cards/", PublicCardListView.as_view(), name="card-list"),
    path("v1/compare/", PublicCompareView.as_view(), name="card-compare"),
    path("v1/recent-changes/", PublicRecentChangesView.as_view(), name="recent-changes"),
    path("v1/data-issues/", PublicDataIssueReportView.as_view(), name="data-issue-create"),
    path("v1/cards/<slug:slug>/", PublicCardDetailView.as_view(), name="card-detail"),
    path("v1/cards/<slug:slug>/sources/", PublicCardSourcesView.as_view(), name="card-sources"),
    path("v1/cards/<slug:slug>/history/", PublicCardHistoryView.as_view(), name="card-history"),
    path(
        "v1/internal/crawl-runs/",
        InternalCrawlRunListView.as_view(),
        name="internal-crawl-run-list",
    ),
    path(
        "v1/internal/crawl-runs/<uuid:run_id>/",
        InternalCrawlRunDetailView.as_view(),
        name="internal-crawl-run-detail",
    ),
    path(
        "v1/internal/source-documents/upload/",
        InternalSourceDocumentUploadView.as_view(),
        name="internal-source-document-upload",
    ),
    path(
        "v1/internal/source-documents/<uuid:document_id>/",
        InternalSourceDocumentDetailView.as_view(),
        name="internal-source-document-detail",
    ),
    path(
        "v1/internal/source-documents/<uuid:document_id>/extraction-runs/",
        InternalExtractionRunListCreateView.as_view(),
        name="internal-extraction-run-list-create",
    ),
    path(
        "v1/internal/dashboard/",
        InternalDashboardView.as_view(),
        name="internal-dashboard",
    ),
    path(
        "v1/internal/observability/",
        InternalObservabilityView.as_view(),
        name="internal-observability",
    ),
    path(
        "v1/internal/extraction-runs/<uuid:run_id>/",
        InternalExtractionRunDetailView.as_view(),
        name="internal-extraction-run-detail",
    ),
    path(
        "v1/internal/review-tasks/",
        InternalReviewTaskListView.as_view(),
        name="internal-review-task-list",
    ),
    path(
        "v1/internal/review-tasks/<uuid:task_id>/decisions/",
        InternalReviewDecisionCreateView.as_view(),
        name="internal-review-task-decision-create",
    ),
    path(
        "v1/internal/extraction-runs/<uuid:run_id>/facts/",
        InternalExtractionFactIngestView.as_view(),
        name="internal-extraction-fact-ingest",
    ),
    path(
        "v1/internal/cards/<uuid:card_id>/review-tasks/",
        InternalReviewTaskCreateView.as_view(),
        name="internal-review-task-create",
    ),
    path(
        "v1/internal/cards/<uuid:card_id>/publish/",
        InternalPublishView.as_view(),
        name="internal-card-publish",
    ),
    path(
        "v1/internal/cards/<uuid:card_id>/audit/",
        InternalCardAuditView.as_view(),
        name="internal-card-audit",
    ),
    path(
        "v1/internal/cards/<uuid:card_id>/variants/",
        InternalVariantListView.as_view(),
        name="internal-variant-list",
    ),
    path(
        "v1/internal/cards/<uuid:card_id>/variants/<uuid:variant_id>/",
        InternalVariantDetailView.as_view(),
        name="internal-variant-detail",
    ),
]
