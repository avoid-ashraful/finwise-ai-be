from datetime import timedelta

import factory
from django.utils import timezone

from apps.core.enums import BankDataSourceKindChoices, FetchMethodChoices


class BankDataSourceFactory(factory.django.DjangoModelFactory):
    bank = factory.SubFactory("apps.catalog.factories.BankFactory")
    kind = BankDataSourceKindChoices.SCHEDULE_OF_CHARGES
    discovery_url = factory.Sequence(lambda n: f"https://bank.example.com/schedules/{n}.pdf")
    strategy_key = "generic_table_pdf"

    class Meta:
        model = "sources.BankDataSource"


class SourceDocumentFactory(factory.django.DjangoModelFactory):
    bank = factory.SubFactory("apps.catalog.factories.BankFactory")
    data_source = factory.SubFactory(BankDataSourceFactory, bank=factory.SelfAttribute("..bank"))
    url = factory.Sequence(lambda n: f"https://bank.example.com/source/{n}.pdf")
    final_url = factory.LazyAttribute(lambda obj: obj.url)
    mime = "application/pdf"
    http_status = 200
    content_hash = factory.Sequence(lambda n: f"hash-{n}")
    bytes_storage_key = factory.Sequence(lambda n: f"source-archives/{n}.pdf")
    byte_size = 128
    fetch_method = FetchMethodChoices.HTTPX
    fetched_at = factory.LazyFunction(timezone.now)
    last_seen_at = factory.LazyAttribute(lambda obj: obj.fetched_at + timedelta(minutes=1))

    class Meta:
        model = "sources.SourceDocument"
