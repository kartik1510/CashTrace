from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Numeric, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TdsRule(Base):
    __tablename__ = "tds_rule"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str]
    rate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    valid_from: Mapped[date]
    valid_to: Mapped[date | None]


class Ruleset(Base):
    __tablename__ = "ruleset"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str]
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    note: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
