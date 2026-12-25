"""Writes a match to the ledger, or reverses it. Nothing is ever deleted."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.audit import record
from app.core.locks import ledger_lock
from app.core.money import ZERO
from app.invoices.models import Invoice
from app.payments.models import BankTransaction
from app.posting.errors import (
    AlreadyPostedError,
    AlreadyReversedError,
    ConflictError,
    NotFoundError,
    PostingError,
    StaleSuggestionError,
)
from app.posting.models import LedgerEntry, Posting
from app.review.models import MatchDecision, MatchLine, MatchSuggestion

__all__ = [
    "AlreadyPostedError",
    "AlreadyReversedError",
    "ConflictError",
    "NotFoundError",
    "PostingError",
    "StaleSuggestionError",
    "apply_suggestion",
    "post",
    "reverse",
]

LINE_KINDS = (("CASH", "cash"), ("TDS", "tds"), ("CHARGE", "charge"), ("ROUNDING", "rounding"))


def _locked_invoices(session: Session, ids: list[int]) -> dict[int, Invoice]:
    # Always in id order, so two postings cannot deadlock each other.
    rows = session.scalars(
        select(Invoice)
        .where(Invoice.id.in_(ids))
        .order_by(Invoice.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {invoice.id: invoice for invoice in rows}


def _out_of_date(
    lines: Sequence[MatchLine], invoices: dict[int, Invoice], *, partial_allowed: bool
) -> bool:
    """True when an invoice no longer owes what the suggestion was built on."""
    for line in lines:
        invoice = invoices[line.invoice_id]
        owed = invoice.total - invoice.amount_settled
        closes = line.cash + line.tds + line.charge + line.rounding
        if closes > owed or (closes != owed and not partial_allowed):
            return True
    return False


def apply_suggestion(session: Session, suggestion_id: int, posted_by: str) -> int | None:
    """Post inside the caller's transaction. None means the suggestion is out of date."""
    suggestion = session.get(MatchSuggestion, suggestion_id)
    if suggestion is None:
        raise NotFoundError("no such suggestion")
    if suggestion.status != "PENDING":
        raise AlreadyPostedError(f"this suggestion is already {suggestion.status.lower()}")
    decision = session.get(MatchDecision, suggestion.decision_id)
    payment = session.get(BankTransaction, decision.bank_transaction_id)
    if payment.status == "POSTED":
        raise AlreadyPostedError("this payment is already posted")

    lines = session.scalars(
        select(MatchLine).where(MatchLine.suggestion_id == suggestion.id).order_by(MatchLine.id)
    ).all()
    invoices = _locked_invoices(session, [line.invoice_id for line in lines])
    if _out_of_date(lines, invoices, partial_allowed=suggestion.source == "MANUAL"):
        suggestion.status = "STALE"
        return None
    if sum((line.cash for line in lines), ZERO) > payment.amount:
        raise ConflictError("more would be posted than was received")

    posting = Posting(
        bank_transaction_id=payment.id,
        suggestion_id=suggestion.id,
        ruleset_id=decision.ruleset_id,
        kind="POST",
        source=suggestion.source,
        posted_by=posted_by,
    )
    session.add(posting)
    session.flush()
    for line in lines:
        invoice = invoices[line.invoice_id]
        for kind, field in LINE_KINDS:
            amount = getattr(line, field)
            if amount:
                session.add(
                    LedgerEntry(
                        posting_id=posting.id, invoice_id=invoice.id, kind=kind, amount=amount
                    )
                )
                invoice.amount_settled += amount
    payment.status = "POSTED"
    suggestion.status = "APPROVED"
    for other in session.scalars(
        select(MatchSuggestion).where(
            MatchSuggestion.decision_id == decision.id,
            MatchSuggestion.id != suggestion.id,
            MatchSuggestion.status == "PENDING",
        )
    ):
        other.status = "STALE"
    record(session, posted_by, "POSTED", "posting", posting.id)
    session.flush()
    return posting.id


def post(session: Session, suggestion_id: int, posted_by: str) -> int:
    try:
        with session.begin():
            ledger_lock(session)
            posting_id = apply_suggestion(session, suggestion_id, posted_by)
    except (StaleDataError, IntegrityError) as error:
        raise ConflictError("someone else changed this at the same moment") from error
    if posting_id is None:
        raise StaleSuggestionError("the invoices changed after this was suggested")
    return posting_id


def _reverse(session: Session, posting_id: int, reversed_by: str) -> int:
    posting = session.get(Posting, posting_id, with_for_update=True)
    if posting is None:
        raise NotFoundError("no such posting")
    if posting.kind != "POST" or posting.reversed_by_id is not None:
        raise AlreadyReversedError("this posting cannot be reversed again")
    reversal = Posting(
        bank_transaction_id=posting.bank_transaction_id,
        suggestion_id=posting.suggestion_id,
        ruleset_id=posting.ruleset_id,
        kind="REVERSAL",
        reverses_id=posting.id,
        source=posting.source,
        posted_by=reversed_by,
    )
    session.add(reversal)
    session.flush()
    entries = session.scalars(select(LedgerEntry).where(LedgerEntry.posting_id == posting.id)).all()
    invoices = _locked_invoices(session, [entry.invoice_id for entry in entries])
    for entry in entries:
        session.add(
            LedgerEntry(
                posting_id=reversal.id,
                invoice_id=entry.invoice_id,
                kind=entry.kind,
                amount=-entry.amount,
            )
        )
        invoices[entry.invoice_id].amount_settled -= entry.amount
    posting.reversed_by_id = reversal.id
    # REVIEW, not UNMATCHED: the next run must not simply post it again.
    session.get(BankTransaction, posting.bank_transaction_id).status = "REVIEW"
    record(session, reversed_by, "REVERSED", "posting", posting.id)
    session.flush()
    return reversal.id


def reverse(session: Session, posting_id: int, reversed_by: str) -> int:
    try:
        with session.begin():
            ledger_lock(session)
            return _reverse(session, posting_id, reversed_by)
    except (StaleDataError, IntegrityError) as error:
        raise ConflictError("someone else changed this at the same moment") from error
