"""The Alembic environment takes an escaped URL and a connection from the caller."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

from migration_support import Scratch, scratch_database

__all__ = ["scratch_database"]

_ROOT = Path(__file__).resolve().parents[2]


def test_a_percent_sign_in_the_password_is_not_interpolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A URL encodes reserved characters with `%`, which the config file also reads."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://moneta:p%40ss@localhost/moneta")
    config = Config(str(_ROOT / "alembic.ini"))
    command.upgrade(config, "c3d4e5f6a7b8", sql=True)
    assert config.get_main_option("sqlalchemy.url") == (
        "postgresql+psycopg://moneta:p%40ss@localhost/moneta"
    )


def test_a_connection_of_the_caller_is_used(
    scratch_database: Scratch, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The command line can migrate on a connection it opened, concurrent indexes included."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://nobody@localhost:1/none")
    engine = create_engine(scratch_database.url)
    config = scratch_database.config
    head = ScriptDirectory.from_config(config).get_current_head()
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        assert MigrationContext.configure(connection).get_current_revision() == head
    engine.dispose()
    assert scratch_database.values("SELECT version_num FROM alembic_version") == [head]
