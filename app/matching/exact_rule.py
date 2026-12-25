"""The note names invoices and the amount is exactly what they still owe."""

from app.core.money import ZERO
from app.matching.references import mentioned
from app.matching.types import (
    Answer,
    AnswerLine,
    PayMode,
    Payment,
    ReasonCode,
    Rejection,
    RuleResult,
    RuleSettings,
    Snapshot,
)


class ExactReferenceRule:
    def apply(self, payment: Payment, snapshot: Snapshot, settings: RuleSettings) -> RuleResult:
        named = mentioned(payment.narration, snapshot.invoices)
        if not named:
            return RuleResult()
        rejections = [
            Rejection((i.id,), ReasonCode.ALREADY_SETTLED) for i in named if i.outstanding == 0
        ]
        open_named = [i for i in named if i.outstanding > 0]
        expected = sum((i.outstanding for i in open_named), ZERO)
        if open_named and expected == payment.amount:
            lines = tuple(AnswerLine(i.id, PayMode.FULL, cash=i.outstanding) for i in open_named)
            score = settings.exact_reference_points + settings.exact_amount_points
            return RuleResult((Answer(lines, score),), tuple(rejections))
        gap = expected - payment.amount
        rejections.append(Rejection(tuple(i.id for i in open_named), ReasonCode.AMOUNT_GAP, gap))
        return RuleResult((), tuple(rejections))
