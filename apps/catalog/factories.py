import factory


class BankFactory(factory.django.DjangoModelFactory):
    name = factory.Sequence(lambda n: f"Bank {n}")
    slug = factory.Sequence(lambda n: f"bank-{n}")

    class Meta:
        model = "catalog.Bank"
