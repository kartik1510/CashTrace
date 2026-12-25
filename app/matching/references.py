"""Finding invoice numbers written in a bank note."""

import re
from collections.abc import Sequence

from app.matching.types import OpenInvoice


def mentioned(narration: str, invoices: Sequence[OpenInvoice]) -> tuple[OpenInvoice, ...]:
    """Invoices whose whole number appears in the note, in the order they appear."""
    text = narration.upper()
    found: list[tuple[int, int, OpenInvoice]] = []
    for invoice in invoices:
        number = invoice.number.upper()
        if number not in text:  # cheap check before the regular expression
            continue
        whole = rf"(?<![A-Z0-9]){re.escape(number)}(?![A-Z0-9])"
        found.extend((m.start(), m.end(), invoice) for m in re.finditer(whole, text))

    kept: dict[int, OpenInvoice] = {}
    for start, end, invoice in sorted(found, key=lambda item: item[0]):
        # "INV-104" inside "INV-104-A" is not a mention of INV-104.
        inside_longer = any(s <= start and end <= e and e - s > end - start for s, e, _ in found)
        if not inside_longer:
            kept[invoice.id] = invoice
    return tuple(kept.values())
