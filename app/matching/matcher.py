"""Runs the rules, then applies the safety checks no rule setting can switch off."""

from collections.abc import Sequence

from app.matching.combination_rule import CombinationRule
from app.matching.named_rule import NamedInvoiceRule
from app.matching.near_rule import NearReferenceRule
from app.matching.payer_name import normalise, points_elsewhere
from app.matching.references import clearly_named, mentioned
from app.matching.types import (
    Answer,
    Decision,
    MatchRule,
    Outcome,
    Payment,
    ReasonCode,
    Rejection,
    RuleSettings,
    Snapshot,
)

# Order matters: the search runs only when the rules before it found nothing.
DEFAULT_RULES: tuple[MatchRule, ...] = (NamedInvoiceRule(), NearReferenceRule(), CombinationRule())


def _blockers(
    payment: Payment,
    snapshot: Snapshot,
    settings: RuleSettings,
    answers: Sequence[Answer],
    complete: bool,
) -> list[Rejection]:
    """Reasons this payment may not post by itself. An empty list means it may."""
    best = answers[0]
    used = tuple(line.invoice_id for line in best.lines)
    named = {invoice.id for invoice in mentioned(payment.narration, snapshot.invoices)}
    blockers = []
    if len(answers) > 1:
        blockers.append(Rejection(used, ReasonCode.MORE_THAN_ONE_ANSWER))
    if not complete:
        blockers.append(Rejection(used, ReasonCode.SEARCH_INCOMPLETE))
    if set(used) != named:
        blockers.append(Rejection(used, ReasonCode.NOT_NAMED))
    elif not named <= clearly_named(
        payment.narration,
        snapshot.invoices,
        {word for c in snapshot.customers for word in normalise(c.name).split()},
    ):
        blockers.append(Rejection(used, ReasonCode.REFERENCE_UNCLEAR))
    owners = {i.customer_id for i in snapshot.invoices if i.id in used}
    if len(owners) > 1 or any(
        points_elsewhere(payment.narration, owner, snapshot.customers) for owner in owners
    ):
        blockers.append(Rejection(used, ReasonCode.NAME_CONFLICT))
    if best.score < settings.auto_post_threshold:
        blockers.append(Rejection(used, ReasonCode.BELOW_THRESHOLD))
    return blockers


def decide(
    payment: Payment,
    snapshot: Snapshot,
    settings: RuleSettings,
    rules: Sequence[MatchRule] = DEFAULT_RULES,
) -> Decision:
    answers: dict[frozenset, Answer] = {}
    rejections: list[Rejection] = []
    complete = True
    for rule in rules:
        if answers and getattr(rule, "only_if_unsettled", False):
            continue
        result = rule.apply(payment, snapshot, settings)
        for answer in result.answers:
            known = answers.get(answer.key)
            if known is None or answer.score > known.score:
                answers[answer.key] = answer
        rejections.extend(result.rejections)
        complete = complete and result.search_complete

    ranked = tuple(sorted(answers.values(), key=lambda a: -a.score))
    if ranked:
        blockers = _blockers(payment, snapshot, settings, ranked, complete)
        outcome = Outcome.REVIEW if blockers else Outcome.AUTO
        return Decision(outcome, ranked, tuple(blockers + rejections), complete)
    named = mentioned(payment.narration, snapshot.invoices)
    if not named:
        rejections.insert(0, Rejection((), ReasonCode.NO_INVOICE_NUMBER))
    outcome = Outcome.REVIEW if named or not complete else Outcome.UNMATCHED
    return Decision(outcome, (), tuple(rejections), complete)
