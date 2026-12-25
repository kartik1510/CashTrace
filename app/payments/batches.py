"""One record per uploaded file, so the same file is never read twice."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record
from app.core.csv_import import sha256
from app.payments.models import ImportBatch


def start_batch(
    session: Session, kind: str, file_name: str, content: bytes, actor: str
) -> tuple[int, bool]:
    """Return (batch id, True when this file has not been seen before)."""
    fingerprint = sha256(content)
    existing = session.scalar(select(ImportBatch).where(ImportBatch.file_sha256 == fingerprint))
    if existing:
        return existing.id, False
    batch = ImportBatch(kind=kind, file_name=file_name[:200], file_sha256=fingerprint)
    session.add(batch)
    session.flush()
    record(session, actor, "IMPORTED", "import_batch", batch.id)
    return batch.id, True
