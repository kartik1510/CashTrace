from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, FetchedValue, ForeignKey, Numeric, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MatchDecision(Base):
    __tablename__ = "match_decision"

    id: Mapped[int] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(server_default=FetchedValue())
    bank_transaction_id: Mapped[int] = mapped_column(ForeignKey("bank_transaction.id"))
    ruleset_id: Mapped[int] = mapped_column(ForeignKey("ruleset.id"))
    outcome: Mapped[str]
    search_complete: Mapped[bool]


class MatchSuggestion(Base):
    __tablename__ = "match_suggestion"

    id: Mapped[int] = mapped_column(primary_key=True)
    decision_id: Mapped[int] = mapped_column(ForeignKey("match_decision.id"))
    rank: Mapped[int]
    score: Mapped[int]
    source: Mapped[str]
    status: Mapped[str] = mapped_column(default="PENDING")
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}


class MatchLine(Base):
    __tablename__ = "match_line"

    id: Mapped[int] = mapped_column(primary_key=True)
    suggestion_id: Mapped[int] = mapped_column(ForeignKey("match_suggestion.id"))
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoice.id"))
    pay_mode: Mapped[str]
    cash: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tds: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    charge: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"))
    rounding: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class MatchRejection(Base):
    __tablename__ = "match_rejection"

    id: Mapped[int] = mapped_column(primary_key=True)
    decision_id: Mapped[int] = mapped_column(ForeignKey("match_decision.id"))
    invoice_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
    reason_code: Mapped[str]
    gap: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str]
    action: Mapped[str]
    entity: Mapped[str]
    entity_id: Mapped[int] = mapped_column(BigInteger)
    at: Mapped[datetime] = mapped_column(server_default=func.now())
