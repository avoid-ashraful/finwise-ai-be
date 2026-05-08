from django.core.exceptions import ValidationError


def validate_currency_code(value: str) -> None:
    if value and len(value) > 8:
        raise ValidationError("Currency code must be 8 characters or fewer.")
