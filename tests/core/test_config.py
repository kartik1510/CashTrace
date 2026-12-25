import re
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from app.core.config import database_url
from tests.support import ROOT


@pytest.fixture
def bare_environment(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    return monkeypatch


def env_file(folder: Path, text: str) -> Path:
    path = folder / ".env"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_password_comes_from_the_env_file(bare_environment, tmp_path):
    url = make_url(database_url(env_file(tmp_path, "# local\nPOSTGRES_PASSWORD=p@ss:word/1\n")))
    assert (url.password, url.host, url.database) == ("p@ss:word/1", "127.0.0.1", "cashtrace")


def test_the_environment_wins_over_the_env_file(bare_environment, tmp_path):
    bare_environment.setenv("POSTGRES_PASSWORD", "from-environment")
    url = make_url(database_url(env_file(tmp_path, "POSTGRES_PASSWORD=from-file\n")))
    assert url.password == "from-environment"


def test_without_a_password_it_says_what_to_do(bare_environment, tmp_path):
    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD"):
        database_url(tmp_path / "missing.env")


def test_no_password_is_written_into_the_code():
    # A connection address with a password in it, or the YAML line that sets one.
    written_out = re.compile(
        r"://[^\s:/@\"']+:[^\s@\"'{}$]+@|^\s*POSTGRES_PASSWORD:\s+[^\s$]", re.MULTILINE
    )
    files = [
        *ROOT.glob("app/**/*.py"),
        *ROOT.glob("alembic/**/*.py"),
        *ROOT.glob("tests/*.py"),
        ROOT / "docker-compose.yml",
    ]
    found = [str(f.relative_to(ROOT)) for f in files if written_out.search(f.read_text("utf-8"))]
    assert found == []
