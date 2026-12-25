"""Runs the matcher over waiting payments and records every decision."""

import logging
from collections import Counter
from dataclasses import dataclass, replace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record
from app.core.locks import ledger_lock
from app.invoices.models import Customer, Invoice
from app.matching.matcher import decide
from app.matching.types import (
    Decision,
    Outcome,
    Payment,
    ReasonCode,
    Rejection,
    Snapshot,
)
from app.payments.models import BankTransaction
from app.posting.errors import AlreadyPostedError, NotFoundError
from app.posting.models import Posting
from app.posting.service import apply_suggestion
from app.review.models import MatchDecision, MatchLine, MatchRejection, MatchSuggestion
from app.review.snapshot import load_snapshot
from app.rules.service import active_rules

MAX_REJECTIONS = 20
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunSummary:
    auto: int
    review: int
    unmatched: int


class _OutOfDate(Exception):
    """Something changed after the run read it."""


@dataclass(frozen=True)
class _Held:
    """What the run read, and how far the data had got when it read it."""

    snapshot: Snapshot
    invoice: int
    customer: int
    posting: int


def _latest(session: Session) -> tuple[int, int, int]:
    """Newest invoice, customer and posting. Imports, approvals and reversals each add one."""
    return tuple(
        session.execute(
            select(
                *(
                    select(func.coalesce(func.max(model.id), 0)).scalar_subquery()
                    for model in (Invoice, Customer, Posting)
                )
            )
        ).one()
    )


def _read(session: Session) -> _Held:
    # Marks first: a change that slips in between then causes a reload, never a miss.
    marks = _latest(session)
    return _Held(load_snapshot(session), *marks)


def store_decision(
    session: Session, payment_id: int, ruleset_id: int, decision: Decision, source: str = "RULES"
) -> list[int]:
    """Save the decision and return the suggestion ids, best first."""
    row = MatchDecision(
        bank_transaction_id=payment_id,
        ruleset_id=ruleset_id,
        outcome=decision.outcome.value,
        search_complete=decision.search_complete,
    )
    session.add(row)
    session.flush()
    suggestion_ids = []
    for rank, answer in enumerate(decision.answers, start=1):
        suggestion = MatchSuggestion(
            decision_id=row.id, rank=rank, score=answer.score, source=source
        )
        session.add(suggestion)
        session.flush()
        suggestion_ids.append(suggestion.id)
        for line in answer.lines:
            session.add(
                MatchLine(
                    suggestion_id=suggestion.id,
                    invoice_id=line.invoice_id,
                    pay_mode=line.mode.value,
                    cash=line.cash,
                    tds=line.tds,
                    charge=line.charge,
                    rounding=line.rounding,
                )
            )
    for rejection in decision.rejections[:MAX_REJECTIONS]:
        session.add(
            MatchRejection(
                decision_id=row.id,
                invoice_ids=list(rejection.invoice_ids),
                reason_code=rejection.reason.value,
                gap=rejection.gap,
            )
        )
    session.flush()
    return suggestion_ids


def retire_suggestions(session: Session, payment_id: int) -> None:
    """A new decision replaces whatever was still waiting for this payment."""
    for suggestion in session.scalars(
        select(MatchSuggestion)
        .join(MatchDecision, MatchSuggestion.decision_id == MatchDecision.id)
        .where(MatchDecision.bank_transaction_id == payment_id, MatchSuggestion.status == "PENDING")
    ):
        suggestion.status = "STALE"


def _as_payment(row: BankTransaction) -> Payment:
    return Payment(row.id, row.value_date, row.amount, row.narration)


def _after_posting(snapshot: Snapshot, decision: Decision) -> Snapshot:
    """The same snapshot with what was just posted taken off, so it need not be read again."""
    closed = {
        line.invoice_id: line.cash + line.tds + line.charge + line.rounding
        for line in decision.answers[0].lines
    }
    invoices = tuple(
        replace(i, amount_settled=i.amount_settled + closed[i.id]) if i.id in closed else i
        for i in snapshot.invoices
    )
    return replace(snapshot, invoices=invoices)


def _match_in_transaction(
    session: Session, payment_id: int, held: _Held | None
) -> tuple[Outcome | None, _Held | None]:
    with session.begin():  # all of one payment, or nothing
        ledger_lock(session)
        row = session.scalar(
            select(BankTransaction)
            .where(BankTransaction.id == payment_id, BankTransaction.status == "UNMATCHED")
            .with_for_update(skip_locked=True)
        )
        if row is None:  # another run has dealt with it
            return None, held
        if held is None or _latest(session) != (held.invoice, held.customer, held.posting):
            held = _read(session)
        ruleset_id, settings = active_rules(session)
        decision = decide(_as_payment(row), held.snapshot, settings)
        suggestion_ids = store_decision(session, row.id, ruleset_id, decision)
        if decision.outcome is Outcome.AUTO:
            posting = apply_suggestion(session, suggestion_ids[0], "SYSTEM")
            if posting is None:
                raise _OutOfDate
            after = _after_posting(held.snapshot, decision)
            return Outcome.AUTO, replace(held, snapshot=after, posting=posting)
        row.status = "REVIEW" if decision.outcome is Outcome.REVIEW else "UNMATCHED"
        return decision.outcome, held


def _record_failure(session: Session, payment_id: int) -> None:
    with session.begin():
        row = session.get(BankTransaction, payment_id, with_for_update=True)
        if row.status != "UNMATCHED":
            return
        ruleset_id, _ = active_rules(session)
        failed = Decision(
            Outcome.REVIEW, (), (Rejection((), ReasonCode.MATCH_FAILED),), search_complete=False
        )
        store_decision(session, payment_id, ruleset_id, failed)
        row.status = "REVIEW"


def _match_waiting(
    session: Session, payment_id: int, held: _Held | None
) -> tuple[Outcome | None, _Held | None]:
    try:
        try:
            return _match_in_transaction(session, payment_id, held)
        except _OutOfDate:
            return _match_in_transaction(session, payment_id, None)  # look again, freshly
    except Exception:
        # One payment that breaks must not hide all the payments after it.
        logger.exception("payment %s could not be matched", payment_id)
        _record_failure(session, payment_id)
        return Outcome.REVIEW, None


def run_matching(session: Session, user: str = "SYSTEM") -> RunSummary:
    with session.begin():
        ledger_lock(session)
        waiting = session.scalars(
            select(BankTransaction.id)
            .where(BankTransaction.status == "UNMATCHED")
            .order_by(BankTransaction.value_date, BankTransaction.id)
        ).all()
        held = _read(session) if waiting else None
        record(session, user, "MATCHING_RUN", "bank_transaction", len(waiting))
    counts: Counter[Outcome] = Counter()
    for payment_id in waiting:
        outcome, held = _match_waiting(session, payment_id, held)
        if outcome is not None:
            counts[outcome] += 1
    return RunSummary(counts[Outcome.AUTO], counts[Outcome.REVIEW], counts[Outcome.UNMATCHED])


def rematch(session: Session, payment_id: int, user: str) -> Outcome:
    """Match one waiting payment again. It only ever suggests."""
    with session.begin():
        ledger_lock(session)
        row = session.get(BankTransaction, payment_id, with_for_update=True)
        if row is None:
            raise NotFoundError("no such payment")
        if row.status == "POSTED":
            raise AlreadyPostedError("this payment is already posted")
        retire_suggestions(session, payment_id)
        ruleset_id, settings = active_rules(session)
        decision = decide(_as_payment(row), load_snapshot(session), settings)
        asked = replace(
            decision,
            outcome=Outcome.REVIEW,
            rejections=(Rejection((), ReasonCode.ASKED_AGAIN), *decision.rejections),
        )
        store_decision(session, row.id, ruleset_id, asked)
        row.status = "REVIEW"
        record(session, user, "REMATCHED", "bank_transaction", row.id)
        return decision.outcome
