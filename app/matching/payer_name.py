"""Does the bank note name a customer other than the one who owes these invoices?"""

import re
from collections.abc import Sequence

from app.matching.types import CustomerName

LEGAL_WORDS = {"PVT", "PRIVATE", "LTD", "LIMITED", "LLP"}


def normalise(text: str) -> str:
    words = re.sub(r"[^A-Z0-9]+", " ", text.upper()).split()
    return " ".join(word for word in words if word not in LEGAL_WORDS)


def customers_named(narration: str, customers: Sequence[CustomerName]) -> set[int]:
    padded = f" {normalise(narration)} "
    return {
        customer.customer_id
        for customer in customers
        if (name := normalise(customer.name)) and f" {name} " in padded
    }


def points_elsewhere(narration: str, customer_id: int, customers: Sequence[CustomerName]) -> bool:
    found = customers_named(narration, customers)
    return bool(found) and customer_id not in found
