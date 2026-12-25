"""Needs the database from docker-compose.yml to be running."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_that_the_database_answers():
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
