"""A database of its own for one command test, because the commands count every user."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, make_url, text

from auth_support import database_url
from moneta import schema
from moneta.jobs.stop import Stop


@pytest.fixture
def empty_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Create a database with no schema, name it in DATABASE_URL, and drop it afterwards.

    Yields:
        Its URL.
    """
    server = make_url(database_url())
    name = f"moneta_cmd_{uuid4().hex[:12]}"
    url = server.set(database=name).render_as_string(hide_password=False)
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    monkeypatch.setenv("DATABASE_URL", url)
    try:
        yield url
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture
def fresh_database(empty_database: str) -> str:
    """The same database at head.

    Returns:
        Its URL.
    """
    schema.upgrade(empty_database, Stop())
    return empty_database
