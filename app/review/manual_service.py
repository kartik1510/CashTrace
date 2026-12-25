"""A person says which invoices a payment has paid."""

from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.locks import ledger_lock
from app.core.money import ZERO
from app.matching.pay_options import tds_due
from app.matching.types import (
    Answer,
    AnswerLine,
    Decision,
    OpenInvoice,
    Outcome,
    PayMode,
    ReasonCode,
    Rejection,
)
from app.payments.models import BankTransaction
from app.posting.errors import (
    AlreadyPostedError,
    ConflictError,
    InvalidChoiceError,
    NotFoundError,
)
from app.posting.service import apply_suggestion
from app.review.run_service import retire_suggestions, store_decision
from app.review.snapshot import load_snapshot
from app.rules.service import active_rules


class ChosenLine(BaseModel):
    invoice_number: str = Field(max_length=40)
    after_tds: bool = False


class Choice(BaseModel):
    lines: list[ChosenLine] = Field(min_length=1, max_length=15)


def _allocate(
    invoice: OpenInvoice, after_tds: bool, remaining: Decimal, tolerance: Decimal
) -> AnswerLine:
    """Give this invoice its share of the money. The last one may be only partly paid."""
    number = invoice.number
    if remaining <= 0:
        raise InvalidChoiceError(f"nothing is left of the payment for {number}")
    tds = tds_due(invoice) if after_tds else ZERO
    if after_tds and not tds:
        raise InvalidChoiceError(f"TDS does not apply to {number}")
    mode = PayMode.AFTER_TDS if after_tds else PayMode.FULL
    wanted = invoice.outstanding - tds
    short_by = wanted - remaining
    if short_by <= 0:
        return AnswerLine(invoice.id, mode, cash=wanted, tds=tds)
    if short_by <= tolerance:
        return AnswerLine(invoice.id, mode, cash=remaining, tds=tds, rounding=short_by)
    if after_tds:
        raise InvalidChoiceError(f"the payment is too small to close {number} after TDS")
    return AnswerLine(invoice.id, mode, cash=remaining)  # a part payment


def _choose(session: Session, payment_id: int, lines: Sequence[ChosenLine], user: str) -> int:
    row = session.get(BankTransaction, payment_id, with_for_update=True)
    if row is None:
        raise NotFoundError("no such payment")
    if row.status == "POSTED":
        raise AlreadyPostedError("this payment is already posted")
    numbers = [line.invoice_number.strip().upper() for line in lines]
    if len(set(numbers)) != len(numbers):
        raise InvalidChoiceError("an invoice was chosen twice")

    ruleset_id, settings = active_rules(session)
    by_number = {invoice.number: invoice for invoice in load_snapshot(session).invoices}
    remaining = row.amount
    shares = []
    for number, line in zip(numbers, lines, strict=True):
        invoice = by_number.get(number)
        if invoice is None:
            raise NotFoundError(f"no invoice called {number}")
        if invoice.outstanding == 0:
            raise AlreadyPostedError(f"{number} has nothing left to pay")
        share = _allocate(invoice, line.after_tds, remaining, settings.tolerance_per_invoice)
        remaining -= share.cash
        shares.append(share)

    retire_suggestions(session, payment_id)
    used = tuple(share.invoice_id for share in shares)
    decision = Decision(
        Outcome.REVIEW,
        (Answer(tuple(shares), score=0),),
        (Rejection(used, ReasonCode.CHOSEN_BY_HAND),),
        search_complete=True,
    )
    [suggestion_id] = store_decision(session, payment_id, ruleset_id, decision, source="MANUAL")
    posting_id = apply_suggestion(session, suggestion_id, user)
    if posting_id is None:
        raise ConflictError("the invoices changed just now; try again")
    return posting_id


def choose(session: Session, payment_id: int, lines: Sequence[ChosenLine], user: str) -> int:
    try:
        with session.begin():
            ledger_lock(session)
            return _choose(session, payment_id, lines, user)
    except (StaleDataError, IntegrityError, OperationalError) as error:
        raise ConflictError("someone else changed this at the same moment") from error
