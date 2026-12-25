"""Creates the web application and plugs in each feature."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.csv_import import CsvImportError
from app.health.router import router as health_router
from app.invoices.router import router as invoices_router
from app.payments.router import router as payments_router

app = FastAPI(title="CashTrace")
for router in (health_router, invoices_router, payments_router):
    app.include_router(router)


@app.exception_handler(CsvImportError)
def bad_csv(_: Request, error: CsvImportError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"line": error.line, "message": str(error)})
