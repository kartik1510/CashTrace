"""Reads a bank statement. Only money received (the credit column) is kept."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.csv_import import (
    CsvImportError,
    parse_amount,
    parse_date,
    read_rows,
    required,
    sha256,
)
from app.core.results import ImportResult
from app.payments.batches import start_batch
from app.payments.models import BankTransaction

COLUMNS = ("account_no", "value_date", "bank_ref", "narration", "credit", "balance")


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
            if not row["credit"]:
                skipped += 1
                continue
            account = required(row, "account_no", line)
            value_date = parse_date(row["value_date"], line)
            amount = parse_amount(row["credit"], line, "credit")
            if amount <= 0:
                raise CsvImportError(line, "credit must be above zero")
            narration = row["narration"]
            # Without a bank reference, the running balance tells equal payments apart.
            line_key = row["bank_ref"] or sha256(
                f"{value_date}|{amount}|{narration}|{row['balance']}".encode()
            )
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
