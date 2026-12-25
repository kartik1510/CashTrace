"""What the review screen reads. Reading only: nothing here changes data."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.invoices.models import Customer, Invoice
from app.matching.pay_options import tds_due
from app.matching.types import ReasonCode
from app.payments.models import BankTransaction
from app.posting.errors import NotFoundError
from app.posting.models import Posting
from app.review.models import MatchDecision, MatchLine, MatchRejection, MatchSuggestion
from app.review.reason_text import describe
from app.review.snapshot import load_snapshot


class PaymentView(BaseModel):
    id: int
    value_date: date
    amount: Decimal
    narration: str
    bank_ref: str
    status: str


class OpenInvoiceView(BaseModel):
    number: str
    customer: str
    invoice_date: date
    owed: Decimal
    tds: Decimal


class LineView(BaseModel):
    invoice_number: str
    customer: str
    pay_mode: str
    cash: Decimal
    tds: Decimal
    charge: Decimal
    rounding: Decimal


class SuggestionView(BaseModel):
    id: int
    score: int
    source: str
    status: str
    lines: list[LineView]


class DecisionView(BaseModel):
    payment: PaymentView
    outcome: str | None
    suggestions: list[SuggestionView]
    reasons: list[str]
    posting_id: int | None


class Summary(BaseModel):
    payments: dict[str, int]
    received: Decimal
    outstanding: Decimal


def payment_view(row: BankTransaction) -> PaymentView:
    return PaymentView(
        id=row.id,
        value_date=row.value_date,
        amount=row.amount,
        narration=row.narration,
        bank_ref=row.line_key[:40],
        status=row.status,
    )


def list_payments(
    session: Session, status: str | None, limit: int, offset: int
) -> tuple[list[PaymentView], int]:
    """One page of payments, oldest first, and how many there are in all."""
    wanted = [BankTransaction.status == status] if status else []
    total = session.scalar(select(func.count()).select_from(BankTransaction).where(*wanted))
    rows = session.scalars(
        select(BankTransaction)
        .where(*wanted)
        .order_by(BankTransaction.value_date, BankTransaction.id)
        .limit(limit)
        .offset(offset)
    )
    return [payment_view(row) for row in rows], total


def open_invoices(session: Session) -> list[OpenInvoiceView]:
    """Everything still owed, for a person choosing by hand."""
    snapshot = load_snapshot(session)
    names = {customer.customer_id: customer.name for customer in snapshot.customers}
    return [
        OpenInvoiceView(
            number=invoice.number,
            customer=names[invoice.customer_id],
            invoice_date=invoice.invoice_date,
            owed=invoice.outstanding,
            tds=tds_due(invoice),
        )
        for invoice in snapshot.invoices
        if invoice.outstanding > 0
    ]


def _suggestions(session: Session, decision_id: int) -> list[SuggestionView]:
    views = []
    for suggestion in session.scalars(
        select(MatchSuggestion)
        .where(MatchSuggestion.decision_id == decision_id)
        .order_by(MatchSuggestion.rank)
    ):
        rows = session.execute(
            select(MatchLine, Invoice.number, Customer.name)
            .join(Invoice, MatchLine.invoice_id == Invoice.id)
            .join(Customer, Invoice.customer_id == Customer.id)
            .where(MatchLine.suggestion_id == suggestion.id)
            .order_by(MatchLine.id)
        )
        lines = [
            LineView(
                invoice_number=number,
                customer=customer,
                pay_mode=line.pay_mode,
                cash=line.cash,
                tds=line.tds,
                charge=line.charge,
                rounding=line.rounding,
            )
            for line, number, customer in rows
        ]
        views.append(
            SuggestionView(
                id=suggestion.id,
                score=suggestion.score,
                source=suggestion.source,
                status=suggestion.status,
                lines=lines,
            )
        )
    return views


def decision_view(session: Session, payment_id: int) -> DecisionView:
    """The newest decision for one payment."""
    payment = session.get(BankTransaction, payment_id)
    if payment is None:
        raise NotFoundError("no such payment")
    decision = session.scalar(
        select(MatchDecision)
        .where(MatchDecision.bank_transaction_id == payment_id)
        .order_by(MatchDecision.seq.desc())
        .limit(1)
    )
    posting_id = session.scalar(
        select(Posting.id).where(
            Posting.bank_transaction_id == payment_id,
            Posting.kind == "POST",
            Posting.reversed_by_id.is_(None),
        )
    )
    if decision is None:
        return DecisionView(
            payment=payment_view(payment),
            outcome=None,
            suggestions=[],
            reasons=[],
            posting_id=posting_id,
        )
    rejections = session.scalars(
        select(MatchRejection)
        .where(MatchRejection.decision_id == decision.id)
        .order_by(MatchRejection.id)
    ).all()
    wanted = {invoice_id for rejection in rejections for invoice_id in rejection.invoice_ids}
    numbers = dict(
        session.execute(select(Invoice.id, Invoice.number).where(Invoice.id.in_(wanted))).all()
    )
    return DecisionView(
        payment=payment_view(payment),
        outcome=decision.outcome,
        suggestions=_suggestions(session, decision.id),
        reasons=[
            describe(ReasonCode(r.reason_code), r.invoice_ids, r.gap, numbers) for r in rejections
        ],
        posting_id=posting_id,
    )


def summary(session: Session) -> Summary:
    counts = {"POSTED": 0, "REVIEW": 0, "UNMATCHED": 0}
    counts.update(
        session.execute(
            select(BankTransaction.status, func.count()).group_by(BankTransaction.status)
        ).all()
    )
    zero = Decimal("0.00")
    received = session.scalar(select(func.coalesce(func.sum(BankTransaction.amount), zero)))
    outstanding = session.scalar(
        select(func.coalesce(func.sum(Invoice.total - Invoice.amount_settled), zero))
    )
    return Summary(payments=counts, received=received, outstanding=outstanding)
