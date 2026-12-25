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
# Characters that can tie a suffix on: INV-104-A, INV-104/2026, INV-104.2
JOINERS = r"[-/_.]+"
# The only joined pieces we know are the bank's: transfer words, IFSC codes, reference numbers.
BANK_PIECE = re.compile(
    r"NEFT|RTGS|IMPS|UPI|CR|DR|TRF|TRANSFER|PAYMENT|[A-Z]{4}0[A-Z0-9]{6}|(?:REF|UTR)[0-9]+"
)


def _is_distinctive(number: str) -> bool:
    letters_and_digits = [c for c in number if c.isalnum()]
    return len(letters_and_digits) >= SHORTEST_CLEAR and any(c.isalpha() for c in number)


def _whole(number: str) -> str:
    return rf"(?<![A-Z0-9]){re.escape(number)}(?![A-Z0-9])"


def _stands_alone(text: str, start: int, end: int, name_words: set[str]) -> bool:
    """False when anything unknown is joined to the front or the back."""
    before = re.search(rf"([A-Z0-9]+){JOINERS}$", text[:start])
    after = re.match(rf"{JOINERS}([A-Z0-9]+)", text[end:])
    return all(
        BANK_PIECE.fullmatch(joined.group(1)) or joined.group(1) in name_words
        for joined in (before, after)
        if joined
    )


def _blank(text: str, numbers: list[str]) -> str:
    """The note with these numbers spaced out, so a list like INV-1/INV-2 reads as two."""
    for number in numbers:
        text = re.sub(_whole(number), lambda m: " " * len(m.group()), text)
    return text


def clearly_named(
    narration: str, invoices: Sequence[OpenInvoice], name_words: set[str]
) -> set[int]:
    """The mentioned invoices whose number cannot sensibly be read as anything else."""
    text = narration.upper()
    named = mentioned(narration, invoices)
    clear = set()
    for invoice in named:
        number = invoice.number.upper()
        if not _is_distinctive(number):
            continue
        rest = _blank(text, [i.number.upper() for i in named if i.id != invoice.id])
        # Every time it appears it must be clean: one doubtful mention is enough to ask.
        found = list(re.finditer(_whole(number), rest))
        if found and all(_stands_alone(rest, m.start(), m.end(), name_words) for m in found):
            clear.add(invoice.id)
    return clear
