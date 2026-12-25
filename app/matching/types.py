"""The shapes the matcher works with. No database and no web code here."""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol

from app.core.money import ZERO, money


@dataclass(frozen=True)
class Payment:
    id: int
    value_date: date
    amount: Decimal
    narration: str


@dataclass(frozen=True)
class OpenInvoice:
    id: int
    number: str
    customer_id: int
    invoice_date: date
    taxable_value: Decimal
    total: Decimal
    amount_settled: Decimal
    tds_rate_percent: Decimal | None

    @property
    def outstanding(self) -> Decimal:
        return self.total - self.amount_settled


@dataclass(frozen=True)
class CustomerName:
    customer_id: int
    name: str


@dataclass(frozen=True)
class Snapshot:
    """What was owed at one moment. Fully paid invoices are included, to explain them."""

    invoices: tuple[OpenInvoice, ...]
    customers: tuple[CustomerName, ...]


MONEY_SETTINGS = {"tolerance_per_invoice", "tolerance_max", "bank_charge_limit"}


@dataclass(frozen=True)
class RuleSettings:
    exact_reference_points: int
    near_reference_points: int
    customer_points: int
    exact_amount_points: int
    deduction_points: int
    auto_post_threshold: int
    tolerance_per_invoice: Decimal
    tolerance_max: Decimal
    bank_charge_limit: Decimal
    max_named_invoices: int
    max_candidates: int
    max_per_answer: int
    window_days: int
    step_budget: int
    # A fee is also capped as a share of the invoice, or it could be most of a small one.
    # It has a default so that rule versions saved before it can still be read.
    bank_charge_max_percent: Decimal = Decimal("2")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RuleSettings":
        values: dict[str, Any] = {}
        for field in fields(cls):
            if field.name not in data:
                continue  # the constructor rejects a missing field that has no default
            if field.name in MONEY_SETTINGS:
                values[field.name] = money(data[field.name])
            elif field.name == "bank_charge_max_percent":
                values[field.name] = Decimal(str(data[field.name]))
            else:
                values[field.name] = int(data[field.name])
        return cls(**values)


class PayMode(StrEnum):
    FULL = "FULL"
    AFTER_TDS = "AFTER_TDS"


@dataclass(frozen=True)
class AnswerLine:
    invoice_id: int
    mode: PayMode
    cash: Decimal
    tds: Decimal = ZERO
    charge: Decimal = ZERO
    rounding: Decimal = ZERO


@dataclass(frozen=True)
class Answer:
    lines: tuple[AnswerLine, ...]
    score: int

    @property
    def key(self) -> frozenset[tuple[int, PayMode]]:
        """Two answers are the same when they use the same invoices in the same way."""
        return frozenset((line.invoice_id, line.mode) for line in self.lines)


class ReasonCode(StrEnum):
    ALREADY_SETTLED = "ALREADY_SETTLED"
    DATED_AFTER_PAYMENT = "DATED_AFTER_PAYMENT"
    OUTSIDE_WINDOW = "OUTSIDE_WINDOW"
    OVER_LIMIT = "OVER_LIMIT"
    NO_TDS_RULE = "NO_TDS_RULE"
    PARTLY_PAID = "PARTLY_PAID"
    AMOUNT_GAP = "AMOUNT_GAP"
    CLOSEST_TOTAL = "CLOSEST_TOTAL"  # found by the search, but it does not fit
    NAME_NOT_RECOGNISED = "NAME_NOT_RECOGNISED"
    NAME_CONFLICT = "NAME_CONFLICT"
    REFERENCE_NOT_EXACT = "REFERENCE_NOT_EXACT"
    REFERENCE_UNCLEAR = "REFERENCE_UNCLEAR"
    NOT_NAMED = "NOT_NAMED"
    BELOW_THRESHOLD = "BELOW_THRESHOLD"
    NO_INVOICE_NUMBER = "NO_INVOICE_NUMBER"
    TOO_MANY_NAMED = "TOO_MANY_NAMED"
    MORE_THAN_ONE_ANSWER = "MORE_THAN_ONE_ANSWER"
    SEARCH_INCOMPLETE = "SEARCH_INCOMPLETE"
    MATCH_FAILED = "MATCH_FAILED"
    ASKED_AGAIN = "ASKED_AGAIN"
    CHOSEN_BY_HAND = "CHOSEN_BY_HAND"


@dataclass(frozen=True)
class Rejection:
    invoice_ids: tuple[int, ...]
    reason: ReasonCode
    gap: Decimal | None = None  # positive: the payment is short by this much


@dataclass(frozen=True)
class RuleResult:
    answers: tuple[Answer, ...] = ()
    rejections: tuple[Rejection, ...] = ()
    search_complete: bool = True


class MatchRule(Protocol):
    def apply(self, payment: Payment, snapshot: Snapshot, settings: RuleSettings) -> RuleResult: ...


class Outcome(StrEnum):
    AUTO = "AUTO"
    REVIEW = "REVIEW"
    UNMATCHED = "UNMATCHED"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    answers: tuple[Answer, ...]
    rejections: tuple[Rejection, ...]
    search_complete: bool
