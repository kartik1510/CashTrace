"""Reads a bank statement. Only money received (the credit column) is kept."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.csv_import import (
    AMOUNT_PATTERN,
    CsvImportError,
    parse_amount,
    parse_date,
    read_rows,
    required,
    sha256,
)
from app.core.money import money
from app.core.results import ImportResult
from app.payments.batches import start_batch
from app.payments.models import BankTransaction

COLUMNS = ("account_no", "value_date", "bank_ref", "narration", "credit", "balance")


def _fallback_key(
    line: int, value_date: date, amount: Decimal, narration: str, row: dict[str, str]
) -> str:
    """Without a bank reference, the running balance tells equal payments apart."""
    balance = row["balance"]
    if not AMOUNT_PATTERN.fullmatch(balance.removeprefix("-")):
        raise CsvImportError(line, "a line needs a bank reference or a plain running balance")
    # Parsed first, so 1500 and 1500.00 are the same line.
    value = money(balance.removeprefix("-")) * (-1 if balance.startswith("-") else 1)
    return sha256(f"{value_date}|{amount}|{narration}|{value}".encode())


def import_statement(
    session: Session, file_name: str, content: bytes, actor: str = "SYSTEM"
) -> ImportResult:
    rows = read_rows(content, COLUMNS)
    with session.begin():
        batch_id, is_new = start_batch(session, "STATEMENT", file_name, content, actor)
        if not is_new:
            return ImportResult(batch_id, 0, len(rows))
        added = skipped = 0
        for line, row in rows:
            credit = row["credit"]
            if not credit or (AMOUNT_PATTERN.fullmatch(credit) and not money(credit)):
                skipped += 1  # no money received on this line
                continue
            account = required(row, "account_no", line)
            value_date = parse_date(row["value_date"], line)
            amount = parse_amount(credit, line, "credit")
            narration = row["narration"]
            line_key = row["bank_ref"] or _fallback_key(line, value_date, amount, narration, row)
            inserted = session.scalar(
                insert(BankTransaction)
                .values(
                    batch_id=batch_id,
                    account_no=account,
                    line_key=line_key,
                    value_date=value_date,
                    amount=amount,
                    narration=narration,
                )
                .on_conflict_do_nothing(index_elements=["account_no", "line_key"])
                .returning(BankTransaction.id)
            )
            if inserted is not None:
                added += 1
                continue
            same = session.scalar(
                select(BankTransaction).where(
                    BankTransaction.account_no == account, BankTransaction.line_key == line_key
                )
            )
            if (same.value_date, same.amount, same.narration) != (value_date, amount, narration):
                # Silently dropping it would lose a payment.
                raise CsvImportError(
                    line, f"bank reference {line_key} was used for another payment"
                )
            skipped += 1
        return ImportResult(batch_id, added, skipped)
