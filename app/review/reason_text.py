"""Turns a reason code and numbers into a sentence. Built by code, never by AI."""

from collections.abc import Mapping, Sequence
from decimal import Decimal

from app.matching.types import ReasonCode

SENTENCES = {
    ReasonCode.ALREADY_SETTLED: "{invoices}: nothing left to pay",
    ReasonCode.DATED_AFTER_PAYMENT: "{invoices}: issued after the money arrived",
    ReasonCode.OUTSIDE_WINDOW: "{invoices}: not searched, older than the search window",
    ReasonCode.OVER_LIMIT: "{invoices}: not searched, too many open invoices",
    ReasonCode.NO_TDS_RULE: "{invoices}: no TDS rate, so only full payment was tried",
    ReasonCode.PARTLY_PAID: "{invoices}: partly paid, so only the rest was tried",
    ReasonCode.NAME_NOT_RECOGNISED: "No customer name found in the note, so no search",
    ReasonCode.NAME_CONFLICT: "{invoices}: the payer name and the invoices do not agree",
    ReasonCode.REFERENCE_NOT_EXACT: "{invoices}: the number in the note is only similar",
    ReasonCode.REFERENCE_UNCLEAR: "{invoices}: the number in the note could be read another way",
    ReasonCode.MATCH_FAILED: "This payment could not be checked; choose its invoices yourself",
    ReasonCode.NOT_NAMED: "The note does not give the exact numbers of {invoices}",
    ReasonCode.BELOW_THRESHOLD: "Its score is below the level needed to post by itself",
    ReasonCode.NO_INVOICE_NUMBER: "The note has no invoice number",
    ReasonCode.TOO_MANY_NAMED: "The note names too many invoices to check automatically",
    ReasonCode.MORE_THAN_ONE_ANSWER: "Another combination gives the same total",
    ReasonCode.SEARCH_INCOMPLETE: "The search stopped at its limit",
    ReasonCode.ASKED_AGAIN: "Matched again at your request: nothing posts until you approve",
    ReasonCode.CHOSEN_BY_HAND: "A person chose these invoices",
}


def describe(
    reason: ReasonCode, invoice_ids: Sequence[int], gap: Decimal | None, numbers: Mapping[int, str]
) -> str:
    invoices = ", ".join(numbers.get(invoice_id, "?") for invoice_id in invoice_ids)
    if reason in (ReasonCode.AMOUNT_GAP, ReasonCode.CLOSEST_TOTAL):
        direction = "short by" if gap > 0 else "over by"
        start = "Closest found: " if reason is ReasonCode.CLOSEST_TOTAL else ""
        return f"{start}{invoices}: {direction} Rs {abs(gap):,.2f}"
    return SENTENCES[reason].format(invoices=invoices)
