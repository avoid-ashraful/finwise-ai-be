from django.db.models import OuterRef, Subquery
from rest_framework import generics

from apps.catalog.models import CreditCard
from apps.core.enums import CardStatusChoices, ReviewDecisionChoices
from apps.extraction.models import ExtractedFact, ReviewDecision

from .serializers import PublicCardDetailSerializer, PublicCardListSerializer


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
