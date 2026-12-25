from datetime import datetime
from decimal import Decimal

from sqlalchemy import FetchedValue, ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Posting(Base):
    __tablename__ = "posting"

    id: Mapped[int] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(server_default=FetchedValue())
    bank_transaction_id: Mapped[int] = mapped_column(ForeignKey("bank_transaction.id"))
    suggestion_id: Mapped[int | None] = mapped_column(ForeignKey("match_suggestion.id"))
    ruleset_id: Mapped[int] = mapped_column(ForeignKey("ruleset.id"))
    kind: Mapped[str]
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("posting.id"))
    reversed_by_id: Mapped[int | None] = mapped_column(ForeignKey("posting.id"))
    source: Mapped[str]
    posted_by: Mapped[str]
    posted_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LedgerEntry(Base):
    __tablename__ = "ledger_entry"

    id: Mapped[int] = mapped_column(primary_key=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("posting.id"))
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoice.id"))
    kind: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
