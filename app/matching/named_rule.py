"""The note names invoices: try each one paid in full or after TDS."""

from dataclasses import replace
from decimal import Decimal
from itertools import product

from app.core.money import ZERO
from app.matching.pay_options import pay_options
from app.matching.references import mentioned
from app.matching.types import (
    Answer,
    AnswerLine,
    OpenInvoice,
    Payment,
    PayMode,
    ReasonCode,
    Rejection,
    RuleResult,
    RuleSettings,
    Snapshot,
)

# How many different answers are kept. More than one already means a person decides.
MAX_ANSWERS = 5


def allowed_difference(count: int, settings: RuleSettings) -> Decimal:
    return min(settings.tolerance_per_invoice * count, settings.tolerance_max)


def with_rounding(lines: tuple[AnswerLine, ...], short_by: Decimal) -> tuple[AnswerLine, ...]:
    """A small shortfall is written off on the largest line. An excess stays unallocated."""
    if short_by <= 0:
        return lines
    largest = max(range(len(lines)), key=lambda i: lines[i].cash)
    line = lines[largest]
    rounded = replace(line, cash=line.cash - short_by, rounding=short_by)
    return (*lines[:largest], rounded, *lines[largest + 1 :])


def reference_score(
    lines: tuple[AnswerLine, ...], reference_points: int, settings: RuleSettings
) -> int:
    in_full = all(line.mode is PayMode.FULL and not line.charge for line in lines)
    return reference_points + (
        settings.exact_amount_points if in_full else settings.deduction_points
    )


def split_usable(
    named: list[OpenInvoice] | tuple[OpenInvoice, ...], payment: Payment
) -> tuple[list[OpenInvoice], list[Rejection]]:
    usable, rejections = [], []
    for invoice in named:
        if invoice.outstanding == 0:
            rejections.append(Rejection((invoice.id,), ReasonCode.ALREADY_SETTLED))
        elif invoice.invoice_date > payment.value_date:
            rejections.append(Rejection((invoice.id,), ReasonCode.DATED_AFTER_PAYMENT))
        else:
            usable.append(invoice)
    return usable, rejections


def _bank_charge_answers(
    invoice: OpenInvoice, payment: Payment, settings: RuleSettings, reference_points: int
) -> list[Answer]:
    """One invoice, short by a little more than rounding: the bank kept a fee."""
    answers = []
    for option in pay_options(invoice):
        short_by = option.cash - payment.amount
        largest_fee = min(
            settings.bank_charge_limit, option.cash * settings.bank_charge_max_percent / 100
        )
        if allowed_difference(1, settings) < short_by <= largest_fee:
            lines = (replace(option, cash=option.cash - short_by, charge=short_by),)
            answers.append(Answer(lines, reference_score(lines, reference_points, settings)))
    return answers


def fit_invoices(
    invoices: list[OpenInvoice], payment: Payment, settings: RuleSettings, reference_points: int
) -> tuple[list[Answer], Decimal | None]:
    """Ways these invoices, all of them, explain the payment; and the closest miss."""
    answers: list[Answer] = []
    closest_gap: Decimal | None = None
    allowed = allowed_difference(len(invoices), settings)
    for choice in product(*(pay_options(invoice) for invoice in invoices)):
        gap = sum((line.cash for line in choice), ZERO) - payment.amount
        if abs(gap) <= allowed:
            lines = with_rounding(choice, gap)
            answers.append(Answer(lines, reference_score(lines, reference_points, settings)))
            if len(answers) >= MAX_ANSWERS:
                break
        elif closest_gap is None or abs(gap) < abs(closest_gap):
            closest_gap = gap
    if not answers and len(invoices) == 1:
        answers = _bank_charge_answers(invoices[0], payment, settings, reference_points)
    return answers, closest_gap


class NamedInvoiceRule:
    def apply(self, payment: Payment, snapshot: Snapshot, settings: RuleSettings) -> RuleResult:
        named = mentioned(payment.narration, snapshot.invoices)
        if not named:
            return RuleResult()
        if len(named) > settings.max_named_invoices:
            ids = tuple(invoice.id for invoice in named)
            return RuleResult(rejections=(Rejection(ids, ReasonCode.TOO_MANY_NAMED),))
        usable, rejections = split_usable(named, payment)
        if not usable:
            return RuleResult(rejections=tuple(rejections))
        answers, closest_gap = fit_invoices(
            usable, payment, settings, settings.exact_reference_points
        )
        if not answers:
            ids = tuple(invoice.id for invoice in usable)
            rejections.append(Rejection(ids, ReasonCode.AMOUNT_GAP, closest_gap))
        return RuleResult(tuple(answers), tuple(rejections))
