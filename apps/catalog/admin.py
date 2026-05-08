from django.contrib import admin

from .models import (
    Bank,
    Benefit,
    CardCategory,
    CreditCard,
    EligibilityRule,
    Fee,
    InterestRate,
    LoungeAccessRule,
    OfferVariant,
    RewardCategory,
    RewardScheme,
)

for model in [
    Bank,
    CardCategory,
    CreditCard,
    OfferVariant,
    Fee,
    InterestRate,
    RewardScheme,
    RewardCategory,
    Benefit,
    LoungeAccessRule,
    EligibilityRule,
]:
    admin.site.register(model)
