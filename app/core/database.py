"""The connection to PostgreSQL."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from app.core.config import database_url


class Base(DeclarativeBase):
    """Parent of every table model."""


# One engine for the whole application. It does not connect until first used.
engine = create_engine(
    database_url(),
    pool_pre_ping=True,  # replace connections that have died
    connect_args={"connect_timeout": 3},  # fail in seconds, not minutes
)


def get_session() -> Iterator[Session]:
    """Give one request its own database session and close it afterwards."""
    with Session(engine) as session:
        yield session
