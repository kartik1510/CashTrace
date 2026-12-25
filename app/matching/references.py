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


# A shorter or all-digit "number" is too easily a date, a phone number or a bank reference.
SHORTEST_CLEAR = 4
# A short piece joined on, like INV-104-A or INV-104/2, may be a different invoice.
LONGEST_SUFFIX = 3


def _is_distinctive(number: str) -> bool:
    letters_and_digits = [c for c in number if c.isalnum()]
    return len(letters_and_digits) >= SHORTEST_CLEAR and any(c.isalpha() for c in number)


def _stands_alone(text: str, start: int, end: int) -> bool:
    """True unless a joiner ties a short extra piece to the front or the back."""
    before = re.search(r"([A-Z0-9]+)[-/_]$", text[:start])
    after = re.match(r"[-/_]([A-Z0-9]+)", text[end:])
    return not any(part and len(part.group(1)) <= LONGEST_SUFFIX for part in (before, after))


def clearly_named(narration: str, invoices: Sequence[OpenInvoice]) -> set[int]:
    """The mentioned invoices whose number cannot sensibly be read as anything else."""
    text = narration.upper()
    clear = set()
    for invoice in mentioned(narration, invoices):
        number = invoice.number.upper()
        whole = rf"(?<![A-Z0-9]){re.escape(number)}(?![A-Z0-9])"
        if _is_distinctive(number) and any(
            _stands_alone(text, match.start(), match.end()) for match in re.finditer(whole, text)
        ):
            clear.add(invoice.id)
    return clear
