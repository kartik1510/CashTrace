from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.core.auth import User
from app.core.database import get_session
from app.core.results import ImportResult
from app.core.upload import read_upload
from app.payments.importer import import_statement

router = APIRouter(tags=["imports"])


@router.post("/imports/statements")
def upload_statement(
    file: UploadFile, user: User, session: Annotated[Session, Depends(get_session)]
) -> ImportResult:
    return import_statement(session, file.filename or "statement.csv", read_upload(file), user)
