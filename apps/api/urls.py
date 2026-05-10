from django.urls import path

from .views import PublicCardDetailView, PublicCardListView

app_name = "api"

urlpatterns = [
    path("v1/cards/", PublicCardListView.as_view(), name="card-list"),
    path("v1/cards/<slug:slug>/", PublicCardDetailView.as_view(), name="card-detail"),
]
