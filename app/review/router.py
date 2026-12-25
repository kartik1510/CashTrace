from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.core.database import get_session
from app.review.run_service import RunSummary, run_matching

router = APIRouter(tags=["review"], dependencies=[Depends(current_user)])


@router.post("/matching/run")
def run(session: Annotated[Session, Depends(get_session)]) -> RunSummary:
    return run_matching(session)
