"""Finding invoice numbers written in a bank note."""

import re
from collections.abc import Sequence

from app.matching.payer_name import normalise
from app.matching.types import CustomerName, OpenInvoice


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
# Characters that can tie a piece on: INV-104-A, INV-104/2026, INV-104.2
JOINERS = r"[-/_.]+"
# The only joined pieces we trust are the bank's. In front of a number: transfer words, IFSC
# codes and reference numbers. Behind it: reference numbers only, since INV-104-CR could be a
# credit note.
BANK_PREFIX = re.compile(
    r"NEFT|RTGS|IMPS|UPI|CR|DR|TRF|TRANSFER|PAYMENT|[A-Z]{4}0[A-Z0-9]{6}|(?:REF|UTR)[0-9]+"
)
BANK_SUFFIX = re.compile(r"(?:REF|UTR)[0-9]+")
# A shorter word from a customer's name, like the "A" in "A & B", says nothing.
SHORTEST_NAME_WORD = 4


def _is_distinctive(number: str) -> bool:
    letters_and_digits = [c for c in number if c.isalnum()]
    return len(letters_and_digits) >= SHORTEST_CLEAR and any(c.isalpha() for c in number)


def _whole(number: str) -> str:
    return rf"(?<![A-Z0-9]){re.escape(number)}(?![A-Z0-9])"


def _joined_pieces(text: str, pattern: str) -> list[str]:
    run = re.search(pattern, text)
    return re.findall(r"[A-Z0-9]+", run.group()) if run else []


def _stands_alone(text: str, start: int, end: int, owner_words: set[str]) -> bool:
    """False when anything unknown is joined anywhere in front of the number or behind it."""
    before = _joined_pieces(text[:start], rf"(?:[A-Z0-9]+{JOINERS})+$")
    after = _joined_pieces(text[end:], rf"^(?:{JOINERS}[A-Z0-9]+)+")
    return all(BANK_PREFIX.fullmatch(p) or p in owner_words for p in before) and all(
        BANK_SUFFIX.fullmatch(p) for p in after
    )


def _owner_words(customer_id: int, customers: Sequence[CustomerName]) -> set[str]:
    return {
        word
        for customer in customers
        if customer.customer_id == customer_id
        for word in normalise(customer.name).split()
        if word.isalpha() and len(word) >= SHORTEST_NAME_WORD
    }


def _blank(text: str, numbers: list[str]) -> str:
    """The note with these numbers spaced out, so a list like INV-1/INV-2 reads as two."""
    for number in numbers:
        text = re.sub(_whole(number), lambda m: " " * len(m.group()), text)
    return text


def clearly_named(
    narration: str, invoices: Sequence[OpenInvoice], customers: Sequence[CustomerName]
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
        words = _owner_words(invoice.customer_id, customers)
        # Every time it appears it must be clean: one doubtful mention is enough to ask.
        found = list(re.finditer(_whole(number), rest))
        if found and all(_stands_alone(rest, m.start(), m.end(), words) for m in found):
            clear.add(invoice.id)
    return clear
