"""Database URL for Alembic and the API. The engine is opened by the caller."""

import os


def database_url() -> str:
    """Return the SQLAlchemy URL.

    Returns:
        `DATABASE_URL` when set, otherwise the local test database.
    """
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://moneta:moneta@localhost:54329/moneta",
    )
