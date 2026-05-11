from apps.core.enums import CardStatusChoices, NetworkChoices

INITIAL_BANKS = [
    {
        "slug": "ebl",
        "name": "Eastern Bank PLC",
        "official_url": "https://www.ebl.com.bd/",
        "cards": [
            {
                "slug": "ebl-visa-signature",
                "display_name": "EBL Visa Signature",
                "network": NetworkChoices.VISA,
                "tier": "SIGNATURE",
            },
            {
                "slug": "ebl-mastercard-world",
                "display_name": "EBL Mastercard World",
                "network": NetworkChoices.MASTERCARD,
                "tier": "WORLD",
            },
        ],
    },
    {
        "slug": "city-bank",
        "name": "The City Bank PLC",
        "official_url": "https://www.thecitybank.com/",
        "cards": [
            {
                "slug": "city-bank-amex-gold",
                "display_name": "City Bank American Express Gold",
                "network": NetworkChoices.AMEX,
                "tier": "GOLD",
            }
        ],
    },
    {
        "slug": "brac-bank",
        "name": "BRAC Bank PLC",
        "official_url": "https://www.bracbank.com/",
        "cards": [
            {
                "slug": "brac-bank-visa-platinum",
                "display_name": "BRAC Bank Visa Platinum",
                "network": NetworkChoices.VISA,
                "tier": "PLATINUM",
            }
        ],
    },
]

DEFAULT_CARD_FIELDS = {
    "status": CardStatusChoices.DRAFT,
    "is_islamic": False,
    "is_dual_currency": False,
}
