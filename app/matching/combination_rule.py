"""Which of one customer's invoices add up to this payment?

Each candidate can be left out, paid in full, or paid after TDS. Trying every choice over
30 invoices is millions of cases, so the candidates are split into two halves: list each
half's selections, then for every left selection look up the right ones that complete it.
"""

from bisect import bisect_left
from datetime import timedelta
from decimal import Decimal

from app.matching.named_rule import (
    MAX_ANSWERS,
    allowed_difference,
    reference_score,
    with_rounding,
)
from app.matching.pay_options import pay_options
from app.matching.payer_name import customers_named
from app.matching.references import mentioned
from app.matching.types import (
    Answer,
    AnswerLine,
    OpenInvoice,
    Payment,
    ReasonCode,
    Rejection,
    RuleResult,
    RuleSettings,
    Snapshot,
)

CLOSEST_REPORTED = 3
# (total in paise, how many invoices, the chosen lines)
Selection = tuple[int, int, tuple[AnswerLine, ...]]


class _OverBudget(Exception):
    pass


def paise(amount: Decimal) -> int:
    return int(amount * 100)


def _selections(invoices: list[OpenInvoice], largest: int, budget: int) -> list[Selection]:
    """Every way to use up to `largest` of these invoices."""
    found: list[Selection] = [(0, 0, ())]
    for invoice in invoices:
        options = [(paise(line.cash), line) for line in pay_options(invoice)]
        found += [
            (total + value, count + 1, (*lines, line))
            for total, count, lines in found
            if count < largest
            for value, line in options
        ]
        if len(found) > budget:
            raise _OverBudget
    return found


def _customer(payment: Payment, snapshot: Snapshot) -> int | None:
    """The one customer named in the note, else the single owner of the named invoices."""
    named = customers_named(payment.narration, snapshot.customers)
    if named:
        return named.pop() if len(named) == 1 else None
    owners = {i.customer_id for i in mentioned(payment.narration, snapshot.invoices)}
    return owners.pop() if len(owners) == 1 else None


def _candidates(
    payment: Payment, snapshot: Snapshot, settings: RuleSettings, customer_id: int
) -> tuple[list[OpenInvoice], list[Rejection]]:
    oldest_allowed = payment.value_date - timedelta(days=settings.window_days)
    qualifying, too_old, too_new = [], [], []
    for invoice in snapshot.invoices:
        if invoice.customer_id != customer_id or invoice.outstanding == 0:
            continue
        if invoice.invoice_date > payment.value_date:
            too_new.append(invoice.id)
        elif invoice.invoice_date < oldest_allowed:
            too_old.append(invoice.id)
        else:
            qualifying.append(invoice)
    qualifying.sort(key=lambda i: (i.invoice_date, i.id))
    skipped = [i.id for i in qualifying[settings.max_candidates :]]
    rejections = [
        Rejection(tuple(ids), reason)
        for ids, reason in (
            (too_old, ReasonCode.OUTSIDE_WINDOW),
            (too_new, ReasonCode.DATED_AFTER_PAYMENT),
            (skipped, ReasonCode.OVER_LIMIT),
        )
        if ids
    ]
    return qualifying[: settings.max_candidates], rejections


class _Join:
    """Puts a left and a right half together and keeps what fits, or what comes closest."""

    def __init__(self, right: list[Selection], settings: RuleSettings) -> None:
        self.by_count: dict[int, list[Selection]] = {}
        for selection in sorted(right, key=lambda item: item[0]):
            self.by_count.setdefault(selection[1], []).append(selection)
        self.totals = {count: [s[0] for s in group] for count, group in self.by_count.items()}
        self.largest = settings.max_per_answer
        self.allowed = [
            paise(allowed_difference(count, settings)) for count in range(self.largest + 1)
        ]

    def _partners(self, left: Selection):
        for count, group in self.by_count.items():
            size = left[1] + count
            if 0 < size <= self.largest:
                yield size, group, self.totals[count]

    def fitting(self, left: list[Selection], target: int):
        for selection in left:
            need = target - selection[0]
            for size, group, totals in self._partners(selection):
                position = bisect_left(totals, need - self.allowed[size])
                while position < len(totals) and totals[position] <= need + self.allowed[size]:
                    yield (
                        selection[0] + totals[position] - target,
                        selection[2] + group[position][2],
                    )
                    position += 1

    def closest(self, left: list[Selection], target: int) -> list[tuple[int, tuple[int, ...]]]:
        best: dict[tuple[int, ...], int] = {}
        worst = None
        for selection in left:
            need = target - selection[0]
            for _, group, totals in self._partners(selection):
                position = bisect_left(totals, need)
                for near in (position - 1, position):
                    if not 0 <= near < len(totals):
                        continue
                    gap = selection[0] + totals[near] - target
                    if worst is not None and abs(gap) >= worst:
                        continue
                    lines = selection[2] + group[near][2]
                    best[tuple(sorted(line.invoice_id for line in lines))] = gap
                    if len(best) > CLOSEST_REPORTED:
                        del best[max(best, key=lambda ids: abs(best[ids]))]
                        worst = max(abs(value) for value in best.values())
        return sorted(((gap, ids) for ids, gap in best.items()), key=lambda item: abs(item[0]))


class CombinationRule:
    # The matcher skips this rule when a cheaper rule has already found an answer.
    only_if_unsettled = True

    def apply(self, payment: Payment, snapshot: Snapshot, settings: RuleSettings) -> RuleResult:
        customer_id = _customer(payment, snapshot)
        if customer_id is None:
            return RuleResult(rejections=(Rejection((), ReasonCode.NAME_NOT_RECOGNISED),))
        candidates, rejections = _candidates(payment, snapshot, settings, customer_id)
        middle = len(candidates) // 2
        try:
            left = _selections(candidates[:middle], settings.max_per_answer, settings.step_budget)
            right = _selections(
                candidates[middle:], settings.max_per_answer, settings.step_budget - len(left)
            )
        except _OverBudget:
            rejections.append(Rejection((), ReasonCode.SEARCH_INCOMPLETE))
            return RuleResult((), tuple(rejections), search_complete=False)

        target = paise(payment.amount)
        join = _Join(right, settings)
        answers: dict[frozenset, Answer] = {}
        for difference, choice in join.fitting(left, target):
            ordered = tuple(sorted(choice, key=lambda line: line.invoice_id))
            lines = with_rounding(ordered, Decimal(difference) / 100)
            answer = Answer(lines, reference_score(lines, settings.customer_points, settings))
            answers[answer.key] = answer
            if len(answers) >= MAX_ANSWERS:
                break
        if not answers:
            rejections.extend(
                Rejection(ids, ReasonCode.CLOSEST_TOTAL, Decimal(gap).scaleb(-2))
                for gap, ids in join.closest(left, target)
            )
        return RuleResult(tuple(answers.values()), tuple(rejections))
