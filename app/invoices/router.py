from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.core.auth import User
from app.core.database import get_session
from app.core.results import ImportResult
from app.core.upload import read_upload
from app.invoices.importer import import_invoices

router = APIRouter(tags=["imports"])


@router.post("/imports/invoices")
def upload_invoices(
    file: UploadFile, user: User, session: Annotated[Session, Depends(get_session)]
) -> ImportResult:
    return import_invoices(session, file.filename or "invoices.csv", read_upload(file), user)
