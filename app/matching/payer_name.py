"""Does the bank note name a customer other than the one who owes these invoices?"""

import re
from collections.abc import Sequence

from app.matching.types import CustomerName

LEGAL_WORDS = {"PVT", "PRIVATE", "LTD", "LIMITED", "LLP"}


def normalise(text: str) -> str:
    words = re.sub(r"[^A-Z0-9]+", " ", text.upper()).split()
    return " ".join(word for word in words if word not in LEGAL_WORDS)


def customers_named(narration: str, customers: Sequence[CustomerName]) -> set[int]:
    """Customers whose whole name is in the note. A name inside a longer one is ignored."""
    words = normalise(narration).split()
    spans: list[tuple[int, int, int]] = []
    for customer in customers:
        name = normalise(customer.name).split()
        if not name:
            continue
        for start in range(len(words) - len(name) + 1):
            if words[start : start + len(name)] == name:
                spans.append((start, start + len(name), customer.customer_id))
    return {
        customer_id
        for start, end, customer_id in spans
        if not any(s <= start and end <= e and e - s > end - start for s, e, _ in spans)
    }


def points_elsewhere(narration: str, customer_id: int, customers: Sequence[CustomerName]) -> bool:
    """True unless the note names no customer, or names only this one."""
    found = customers_named(narration, customers)
    return bool(found) and found != {customer_id}
