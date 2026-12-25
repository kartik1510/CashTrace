"""Runs the matcher over waiting payments and records every decision."""

from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.matching.matcher import decide
from app.matching.types import Decision, Outcome, Payment
from app.payments.models import BankTransaction
from app.posting.service import apply_suggestion
from app.review.models import MatchDecision, MatchLine, MatchRejection, MatchSuggestion
from app.review.snapshot import load_snapshot
from app.rules.service import active_rules

MAX_REJECTIONS = 20


@dataclass(frozen=True)
class RunSummary:
    auto: int
    review: int
    unmatched: int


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


def match_one(session: Session, payment_id: int) -> Outcome | None:
    """Decide one payment in the caller's transaction. None if another run has it."""
    row = session.scalar(
        select(BankTransaction)
        .where(BankTransaction.id == payment_id, BankTransaction.status == "UNMATCHED")
        .with_for_update(skip_locked=True)
    )
    if row is None:
        return None
    ruleset_id, settings = active_rules(session)
    payment = Payment(row.id, row.value_date, row.amount, row.narration)
    decision = decide(payment, load_snapshot(session), settings)
    suggestion_ids = store_decision(session, row.id, ruleset_id, decision)
    if decision.outcome is Outcome.AUTO:
        if apply_suggestion(session, suggestion_ids[0], "SYSTEM") is not None:
            return Outcome.AUTO
        row.status = "REVIEW"
        return Outcome.REVIEW
    row.status = "REVIEW" if decision.outcome is Outcome.REVIEW else "UNMATCHED"
    return decision.outcome


def run_matching(session: Session) -> RunSummary:
    with session.begin():
        waiting = session.scalars(
            select(BankTransaction.id)
            .where(BankTransaction.status == "UNMATCHED")
            .order_by(BankTransaction.value_date, BankTransaction.id)
        ).all()
    counts: Counter[Outcome] = Counter()
    for payment_id in waiting:
        with session.begin():  # one transaction per payment: all of it or nothing
            outcome = match_one(session, payment_id)
        if outcome is not None:
            counts[outcome] += 1
    return RunSummary(counts[Outcome.AUTO], counts[Outcome.REVIEW], counts[Outcome.UNMATCHED])
