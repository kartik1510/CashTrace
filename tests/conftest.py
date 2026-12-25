"""Shared test setup. Tests use their own database, whose name must end in _test."""

import os
import re
from collections.abc import Iterator

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://cashtrace:cashtrace@127.0.0.1:5432/cashtrace_test",
)
# This must happen before anything imports the application.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
# Made-up sign-ins that exist only in tests.
os.environ["CASHTRACE_USERS"] = "meera:test-token-meera,ravi:test-token-ravi"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import engine  # noqa: E402
from tests.support import ROOT, clean_database  # noqa: E402


def _create_test_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    # The tests empty every table, so never let them near a real database.
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", url.database or ""):
        raise RuntimeError(f"refusing to test against {url.database!r}: name must end in _test")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        found = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        )
        if not found:
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    _create_test_database()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


@pytest.fixture(autouse=True)
def empty_tables(migrated_database: None) -> None:
    clean_database()


@pytest.fixture
def db() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
