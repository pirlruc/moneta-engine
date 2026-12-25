"""An empty database that one test can migrate up and down."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import migration_rows
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, make_url, text

from auth_support import database_url

_ROOT = Path(__file__).resolve().parents[2]
RELEASED = "c3d4e5f6a7b8"
VALIDATED = "e5f6a7b8c9d0"


@dataclass(frozen=True)
class Scratch:
    """One database of the test server, and the Alembic configuration that names it."""

    url: URL
    config: Config

    def upgrade(self, revision: str) -> None:
        """Migrate up."""
        command.upgrade(self.config, revision)

    def downgrade(self, revision: str) -> None:
        """Migrate down."""
        command.downgrade(self.config, revision)

    def connect(self) -> psycopg.Connection[tuple[object, ...]]:
        """Open a driver connection that commits when its block ends."""
        plain = self.url.set(drivername="postgresql")
        return psycopg.connect(plain.render_as_string(hide_password=False))

    def counts(self) -> dict[str, int]:
        """Return the rows of every table."""
        with self.connect() as connection:
            return migration_rows.counts(connection)

    def run(self, statement: str, **values: object) -> None:
        """Run one statement and commit it."""
        engine = create_engine(self.url)
        try:
            with engine.begin() as connection:
                connection.execute(text(statement), values)
        finally:
            engine.dispose()

    def values(self, statement: str) -> list[str]:
        """Return the first column of a query."""
        engine = create_engine(self.url)
        try:
            with engine.connect() as connection:
                rows: Sequence[object] = connection.scalars(text(statement)).all()
                return [str(value) for value in rows]
        finally:
            engine.dispose()


@pytest.fixture(name="scratch_database")
def scratch_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[Scratch]:
    """Create an empty database, and drop it after the test."""
    server = make_url(database_url())
    name = f"moneta_migration_{uuid4().hex[:12]}"
    url = server.set(database=name)
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    try:
        yield Scratch(url, Config(str(_ROOT / "alembic.ini")))
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()
