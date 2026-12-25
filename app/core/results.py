from dataclasses import dataclass


@dataclass(frozen=True)
class ImportResult:
    batch_id: int
    added: int
    skipped: int
