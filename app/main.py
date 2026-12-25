"""Creates the web application and plugs in each feature."""

from fastapi import FastAPI

from app.health.router import router as health_router

app = FastAPI(title="CashTrace")
app.include_router(health_router)
