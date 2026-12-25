"""Every model must match its table: selecting it fails if a column is wrong."""

from sqlalchemy import select

from app.core.audit import AuditLog
from app.invoices.models import Customer, Invoice
from app.payments.models import BankTransaction, ImportBatch
from app.posting.models import LedgerEntry, Posting
from app.review.models import (
    MatchDecision,
    MatchLine,
    MatchRejection,
    MatchSuggestion,
)
from app.rules.models import Ruleset, TdsRule

MODELS = (
    TdsRule,
    Ruleset,
    Customer,
    Invoice,
    ImportBatch,
    BankTransaction,
    MatchDecision,
    MatchSuggestion,
    MatchLine,
    MatchRejection,
    Posting,
    LedgerEntry,
    AuditLog,
)


def test_every_model_can_be_read(db):
    for model in MODELS:
        db.execute(select(model).limit(1))
