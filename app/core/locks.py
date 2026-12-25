"""One writer at a time for the ledger.

Matching, approving, choosing and reversing all change the same invoices. Letting them take
turns avoids deadlocks. The database constraints still stand behind this.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

LEDGER_LOCK = 4711


def ledger_lock(session: Session) -> None:
    """Held until the current transaction ends."""
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LEDGER_LOCK})
