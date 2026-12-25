"""Creates the web application and plugs in each feature."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.body_limit import BodyLimit
from app.core.csv_import import CsvImportError
from app.core.upload import MAX_BODY_BYTES
from app.health.router import router as health_router
from app.invoices.router import router as invoices_router
from app.payments.router import router as payments_router
from app.posting.errors import PostingError
from app.posting.router import router as posting_router
from app.review.router import router as review_router
from app.web.router import router as web_router

app = FastAPI(title="CashTrace")
app.add_middleware(BodyLimit, max_bytes=MAX_BODY_BYTES)
for router in (
    web_router,
    health_router,
    invoices_router,
    payments_router,
    review_router,
    posting_router,
):
    app.include_router(router)


@app.exception_handler(CsvImportError)
def bad_csv(_: Request, error: CsvImportError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"line": error.line, "message": str(error)})


@app.exception_handler(PostingError)
def posting_refused(_: Request, error: PostingError) -> JSONResponse:
    return JSONResponse(status_code=error.status_code, content={"detail": str(error)})
