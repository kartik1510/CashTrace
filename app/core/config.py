"""Settings, read from environment variables."""

import os

# The default matches docker-compose.yml. Set DATABASE_URL to use another database.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://cashtrace:cashtrace@127.0.0.1:5432/cashtrace",
)
