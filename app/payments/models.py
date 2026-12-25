from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import FetchedValue, ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ImportBatch(Base):
    __tablename__ = "import_batch"

    id: Mapped[int] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(server_default=FetchedValue())
    kind: Mapped[str]
    file_name: Mapped[str]
    file_sha256: Mapped[str]
    imported_at: Mapped[datetime] = mapped_column(server_default=func.now())


class BankTransaction(Base):
    __tablename__ = "bank_transaction"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.id"))
    account_no: Mapped[str]
    line_key: Mapped[str]
    value_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    narration: Mapped[str]
    status: Mapped[str] = mapped_column(default="UNMATCHED")
