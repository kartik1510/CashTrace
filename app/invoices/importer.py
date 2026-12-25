"""Reads the invoices file."""

import re
import unicodedata
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csv_import import CsvImportError, parse_amount, parse_date, read_rows, required
from app.core.locks import ledger_lock
from app.core.results import ImportResult
from app.invoices.models import Customer, Invoice
from app.matching.payer_name import normalise
from app.payments.batches import start_batch
from app.rules.models import TdsRule

COLUMNS = (
    "customer",
    "invoice_number",
    "invoice_date",
    "taxable_value",
    "gst_amount",
    "total",
    "tds_code",
)
# No spaces: a payment note is split on them when we look for invoice numbers.
NUMBER_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9/_-]{0,39}")


def _tds_rule_id(rules: list[TdsRule], code: str, on: date, line: int) -> int | None:
    if not code:
        return None
    for rule in rules:
        if (
            rule.code == code
            and rule.valid_from <= on
            and (rule.valid_to is None or on <= rule.valid_to)
        ):
            return rule.id
    raise CsvImportError(line, f"no TDS rate called {code!r} on {on}")


def _identity(name: str) -> str:
    """Same business only if it differs by nothing but case, spacing and punctuation."""
    folded = unicodedata.normalize("NFKC", name).casefold()
    # Keeps letters, digits and marks of every script; only punctuation and spaces go.
    kept = (c if unicodedata.category(c)[0] in "LNM" else " " for c in folded)
    return " ".join("".join(kept).split())


def _customer_id(session: Session, known: dict[str, tuple[int, str]], name: str, line: int) -> int:
    who = _identity(name)
    if who in known:
        return known[who][0]
    # Matching would read these as one name, but they may be two businesses. Ask, do not guess.
    for _, other_name in known.values():
        if normalise(other_name) == normalise(name):
            raise CsvImportError(
                line, f"{name!r} looks like the customer {other_name!r}: use one spelling"
            )
    customer = Customer(name=name)
    session.add(customer)
    session.flush()
    known[who] = (customer.id, name)
    return customer.id


def import_invoices(
    session: Session, file_name: str, content: bytes, actor: str = "SYSTEM"
) -> ImportResult:
    rows = read_rows(content, COLUMNS)
    with session.begin():
        ledger_lock(session)  # a matching run must not post on a half-seen list
        batch_id, is_new = start_batch(session, "INVOICES", file_name, content, actor)
        if not is_new:
            return ImportResult(batch_id, 0, len(rows))
        customers = {_identity(c.name): (c.id, c.name) for c in session.scalars(select(Customer))}
        rules = list(session.scalars(select(TdsRule)))
        added = skipped = 0
        for line, row in rows:
            number = required(row, "invoice_number", line).upper()
            if not NUMBER_PATTERN.fullmatch(number):
                raise CsvImportError(
                    line, f"invoice number may not contain spaces or symbols: {number!r}"
                )
            invoice_date = parse_date(row["invoice_date"], line)
            taxable = parse_amount(row["taxable_value"], line, "taxable_value")
            gst = parse_amount(row["gst_amount"], line, "gst_amount")
            total = parse_amount(row["total"], line, "total")
            if total != taxable + gst or total <= 0:
                raise CsvImportError(
                    line, "total must be taxable_value plus gst_amount, above zero"
                )
            values = {
                "customer_id": _customer_id(
                    session, customers, required(row, "customer", line), line
                ),
                "invoice_date": invoice_date,
                "taxable_value": taxable,
                "gst_amount": gst,
                "total": total,
                "tds_rule_id": _tds_rule_id(rules, row["tds_code"], invoice_date, line),
            }
            existing = session.scalar(select(Invoice).where(Invoice.number == number))
            if existing:
                if any(getattr(existing, key) != value for key, value in values.items()):
                    raise CsvImportError(line, f"{number} already exists with different details")
                skipped += 1
                continue
            session.add(Invoice(number=number, **values))
            session.flush()
            added += 1
        return ImportResult(batch_id, added, skipped)
