from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.auth import User, current_user
from app.core.database import get_session
from app.posting.service import post
from app.review import views
from app.review.manual_service import Choice, choose
from app.review.run_service import RunSummary, rematch, run_matching
from app.review.suggestion_service import reject

# Every route here needs a signed-in user.
router = APIRouter(tags=["review"], dependencies=[Depends(current_user)])
Db = Annotated[Session, Depends(get_session)]


@router.get("/me")
def me(user: User) -> dict[str, str]:
    return {"user": user}


@router.post("/matching/run")
def run(user: User, session: Db) -> RunSummary:
    return run_matching(session, user)


@router.get("/payments")
def payments(
    session: Db,
    response: Response,
    status: Literal["UNMATCHED", "REVIEW", "POSTED"] | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[views.PaymentView]:
    page, total = views.list_payments(session, status, limit, offset)
    response.headers["X-Total-Count"] = str(total)
    return page


@router.post("/payments/{payment_id}/rematch")
def match_again(payment_id: int, user: User, session: Db) -> dict[str, str]:
    return {"outcome": rematch(session, payment_id, user).value}


@router.post("/payments/{payment_id}/choose")
def choose_invoices(payment_id: int, choice: Choice, user: User, session: Db) -> dict[str, int]:
    return {"posting_id": choose(session, payment_id, choice.lines, user)}


@router.get("/invoices/open")
def invoices_still_owed(session: Db) -> list[views.OpenInvoiceView]:
    return views.open_invoices(session)


@router.get("/payments/{payment_id}/decision")
def decision(payment_id: int, session: Db) -> views.DecisionView:
    return views.decision_view(session, payment_id)


@router.post("/suggestions/{suggestion_id}/approve")
def approve(suggestion_id: int, user: User, session: Db) -> dict[str, int]:
    return {"posting_id": post(session, suggestion_id, user)}


@router.post("/suggestions/{suggestion_id}/reject")
def reject_suggestion(suggestion_id: int, user: User, session: Db) -> dict[str, str]:
    reject(session, suggestion_id, user)
    return {"status": "REJECTED"}


@router.get("/reports/summary")
def report(session: Db) -> views.Summary:
    return views.summary(session)
