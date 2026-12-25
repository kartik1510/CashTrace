from alembic import command
from alembic.config import Config

from app.core.database import engine
from tests.support import ROOT, data_file, query, signed_in


def test_migrations_can_be_undone_and_redone_on_a_database_with_data():
    client = signed_in()
    client.post("/imports/invoices", files={"file": ("i.csv", data_file("invoices.csv"))})
    client.post("/imports/statements", files={"file": ("s.csv", data_file("statement.csv"))})
    client.post("/matching/run")
    config = Config(str(ROOT / "alembic.ini"))
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        assert query("SELECT count(*) FROM ruleset")[0][0] == 1
    finally:
        command.upgrade(config, "head")  # leave the tables there for the other tests
        engine.dispose()
