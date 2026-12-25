from datetime import date
from decimal import Decimal
from typing import ClassVar

from sqlalchemy import FetchedValue, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Customer(Base):
    __tablename__ = "customer"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]


class Invoice(Base):
    __tablename__ = "invoice"

    id: Mapped[int] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(server_default=FetchedValue())
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id"))
    number: Mapped[str]
    invoice_date: Mapped[date]
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    gst_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tds_rule_id: Mapped[int | None] = mapped_column(ForeignKey("tds_rule.id"))
    amount_settled: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"))
    version: Mapped[int] = mapped_column()

    # Saving fails if someone else changed the row first.
    __mapper_args__: ClassVar = {"version_id_col": version}
