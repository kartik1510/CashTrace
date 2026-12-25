from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.audit import record
from app.core.locks import ledger_lock
from app.posting.errors import AlreadyPostedError, ConflictError, NotFoundError
from app.review.models import MatchSuggestion


def reject(session: Session, suggestion_id: int, user: str) -> None:
    try:
        with session.begin():
            ledger_lock(session)
            suggestion = session.get(MatchSuggestion, suggestion_id, with_for_update=True)
            if suggestion is None:
                raise NotFoundError("no such suggestion")
            if suggestion.status != "PENDING":
                raise AlreadyPostedError(f"this suggestion is already {suggestion.status.lower()}")
            suggestion.status = "REJECTED"
            record(session, user, "REJECTED", "match_suggestion", suggestion.id)
    except (StaleDataError, IntegrityError) as error:
        raise ConflictError("someone else changed this at the same moment") from error
