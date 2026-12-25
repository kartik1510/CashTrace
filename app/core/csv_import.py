"""Reading uploaded CSV files strictly: anything unclear is refused, never guessed."""

import csv
import hashlib
import io
import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from app.core.money import money

DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
AMOUNT_PATTERN = re.compile(r"[0-9]{1,12}(\.[0-9]{1,2})?")


class CsvImportError(Exception):
    """A bad file. `line` is the line number as a spreadsheet shows it."""

    def __init__(self, line: int, message: str) -> None:
        super().__init__(message)
        self.line = line


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_rows(content: bytes, columns: Sequence[str]) -> list[tuple[int, dict[str, str]]]:
    try:
        # utf-8-sig drops the byte-order mark that Excel adds.
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvImportError(1, "the file is not UTF-8 text") from None
    reader = csv.DictReader(io.StringIO(decoded, newline=""))
    if reader.fieldnames is None or [name.strip() for name in reader.fieldnames] != list(columns):
        raise CsvImportError(1, f"the first line must be: {','.join(columns)}")
    rows = []
    for row in reader:
        if None in row or None in row.values():
            raise CsvImportError(reader.line_num, "wrong number of values")
        rows.append((reader.line_num, {key.strip(): value.strip() for key, value in row.items()}))
    return rows


def parse_date(value: str, line: int) -> date:
    if not DATE_PATTERN.fullmatch(value):
        raise CsvImportError(line, f"date must look like 2026-11-30, not {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise CsvImportError(line, f"no such date: {value}") from None


def parse_amount(value: str, line: int, column: str) -> Decimal:
    if not AMOUNT_PATTERN.fullmatch(value):
        raise CsvImportError(line, f"{column} must be a plain number like 1200.50, not {value!r}")
    return money(value)


def required(row: dict[str, str], column: str, line: int) -> str:
    if not row[column]:
        raise CsvImportError(line, f"{column} is empty")
    return row[column]
