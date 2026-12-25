from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import User
from app.core.database import get_session
from app.posting.service import reverse

router = APIRouter(tags=["posting"])


@router.post("/postings/{posting_id}/reverse")
def reverse_posting(
    posting_id: int, user: User, session: Annotated[Session, Depends(get_session)]
) -> dict[str, int]:
    return {"reversal_id": reverse(session, posting_id, user)}
