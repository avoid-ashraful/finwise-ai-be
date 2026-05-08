from decimal import Decimal


def decimal_or_none(value):
    if value in (None, ""):
        return None
    return Decimal(str(value))
