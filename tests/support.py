"""Helpers shared by several test files."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import engine
from app.main import app

ROOT = Path(__file__).resolve().parent.parent
DATA_TABLES = (
    "ledger_entry",
    "posting",
    "match_rejection",
    "match_line",
    "match_suggestion",
    "match_decision",
    "bank_transaction",
    "invoice",
    "import_batch",
    "customer",
    "audit_log",
)


def clean_database() -> None:
    """Empty every data table. Settings (rule versions, TDS rates) stay."""
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {', '.join(DATA_TABLES)} RESTART IDENTITY CASCADE"))


def data_file(name: str) -> bytes:
    return (ROOT / "tests" / "data" / name).read_bytes()


def signed_in(user: str = "meera") -> TestClient:
    return TestClient(app, headers={"Authorization": f"Bearer test-token-{user}"})


def query(sql: str, **values):
    """All rows of a read, on a fresh connection, so it sees only what was committed."""
    with engine.connect() as connection:
        return connection.execute(text(sql), values).all()
