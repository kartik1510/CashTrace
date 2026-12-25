"""Settings, read from environment variables, with an optional .env file for this computer."""

import os
from pathlib import Path

from sqlalchemy.engine import URL

# Next to docker-compose.yml, which reads the same file. Git ignores it.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def setting(name: str, env_file: Path = ENV_FILE) -> str | None:
    """The environment variable, else the line NAME=value in the .env file."""
    if name in os.environ:
        return os.environ[name]
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() == name:
                return value.strip()
    return None


def database_url(env_file: Path = ENV_FILE) -> str:
    """DATABASE_URL if given; otherwise the local database with its password."""
    url = setting("DATABASE_URL", env_file)
    if url:
        return url
    password = setting("POSTGRES_PASSWORD", env_file)
    if not password:
        raise RuntimeError("Set POSTGRES_PASSWORD: copy .env.example to .env and edit it.")
    # URL.create escapes characters such as @ or / in the password.
    return URL.create(
        "postgresql+psycopg",
        username="cashtrace",
        password=password,
        host="127.0.0.1",
        port=5432,
        database="cashtrace",
    ).render_as_string(hide_password=False)
