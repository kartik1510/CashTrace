"""Numbers that are almost an invoice number. These only ever make suggestions."""

import re
from collections.abc import Sequence

from app.matching.named_rule import fit_invoices, split_usable
from app.matching.references import mentioned
from app.matching.types import (
    Answer,
    OpenInvoice,
    Payment,
    ReasonCode,
    Rejection,
    RuleResult,
    RuleSettings,
    Snapshot,
)

SHORTEST_GUESSED = 5  # shorter numbers differ by one character far too easily
LONGEST_JOIN = 3  # "INV 104 A" is three words in a note


def key(text: str) -> str:
    """Capitals and digits only, without leading zeros: inv-01042 and INV1042 are equal."""
    compact = re.sub(r"[^A-Z0-9]", "", text.upper())
    return re.sub(r"[0-9]+", lambda run: run.group().lstrip("0") or "0", compact)


def note_keys(narration: str) -> set[str]:
    words = re.findall(r"[A-Z0-9]+", narration.upper())
    return {
        key("".join(words[start : start + length]))
        for length in range(1, LONGEST_JOIN + 1)
        for start in range(len(words) - length + 1)
    }


def one_edit_apart(first: str, second: str) -> bool:
    """Exactly one character changed, added or missing."""
    if first == second or abs(len(first) - len(second)) > 1:
        return False
    short, long = sorted((first, second), key=len)
    at = next((i for i, (a, b) in enumerate(zip(short, long)) if a != b), len(short))
    skip = 1 if len(short) == len(long) else 0
    return short[at + skip :] == long[at + 1 :]


def near_invoices(
    narration: str, invoices: Sequence[OpenInvoice], exact: set[int]
) -> tuple[list[OpenInvoice], list[OpenInvoice]]:
    """(same number written differently, numbers with one character wrong)."""
    keys = note_keys(narration)
    rewritten, one_off = [], []
    for invoice in invoices:
        wanted = key(invoice.number)
        if invoice.id in exact or len(wanted) < SHORTEST_GUESSED:
            continue
        if wanted in keys:
            rewritten.append(invoice)
        elif any(any(c.isdigit() for c in k) and one_edit_apart(k, wanted) for k in keys):
            one_off.append(invoice)
    return rewritten, one_off


class NearReferenceRule:
    only_if_unsettled = True

    def apply(self, payment: Payment, snapshot: Snapshot, settings: RuleSettings) -> RuleResult:
        exact = mentioned(payment.narration, snapshot.invoices)
        exact_ids = {invoice.id for invoice in exact}
        rewritten, one_off = near_invoices(payment.narration, snapshot.invoices, exact_ids)
        if rewritten:
            # The same numbers, written differently: they belong together with the exact ones.
            groups = [list(exact) + rewritten]
        else:
            # A wrong character could mean any of these, so try each on its own.
            groups = [[invoice] for invoice in one_off]

        answers: list[Answer] = []
        for group in groups:
            usable, _ = split_usable(group, payment)
            if len(usable) == len(group) <= settings.max_named_invoices:
                found, _ = fit_invoices(usable, payment, settings, settings.near_reference_points)
                answers.extend(found)
        if not answers:
            return RuleResult()
        used = tuple(sorted({line.invoice_id for answer in answers for line in answer.lines}))
        return RuleResult(tuple(answers), (Rejection(used, ReasonCode.REFERENCE_NOT_EXACT),))
