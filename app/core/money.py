"""Money is always Decimal with two places. A float is refused."""

from decimal import Decimal

PAISE = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: str | int | Decimal) -> Decimal:
    if isinstance(value, float):
        raise TypeError("money must not be built from a float")
    amount = Decimal(value)
    if amount != amount.quantize(PAISE):
        raise ValueError(f"more than two decimal places: {value}")
    return amount.quantize(PAISE)
