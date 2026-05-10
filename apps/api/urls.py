from django.urls import path

from .views import (
    InternalPublishView,
    InternalReviewDecisionCreateView,
    InternalReviewTaskCreateView,
    InternalReviewTaskListView,
    PublicCardDetailView,
    PublicCardListView,
)

app_name = "api"

urlpatterns = [
    path("v1/cards/", PublicCardListView.as_view(), name="card-list"),
    path("v1/cards/<slug:slug>/", PublicCardDetailView.as_view(), name="card-detail"),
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
        "v1/internal/cards/<uuid:card_id>/review-tasks/",
        InternalReviewTaskCreateView.as_view(),
        name="internal-review-task-create",
    ),
    path(
        "v1/internal/cards/<uuid:card_id>/publish/",
        InternalPublishView.as_view(),
        name="internal-card-publish",
    ),
]
