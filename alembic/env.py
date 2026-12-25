"""Runs the database migrations against the database in DATABASE_URL."""

from sqlalchemy import create_engine, pool

from alembic import context
from app.core.config import database_url


def run_migrations() -> None:
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
