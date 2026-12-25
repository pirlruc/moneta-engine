"""The Alembic environment takes an escaped URL and a connection from the caller."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import Script, ScriptDirectory
from sqlalchemy import create_engine

from migration_support import RELEASED as _RELEASED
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


def test_an_attribute_that_is_not_a_connection_is_refused(scratch_database: Scratch) -> None:
    """A wrong value is not ignored in favour of the configured database."""
    config = scratch_database.config
    config.attributes["connection"] = "postgresql://elsewhere"
    with pytest.raises(TypeError, match="connection"):
        command.upgrade(config, "head")


def test_every_new_revision_limits_its_lock_wait() -> None:
    """A statement that waits for a lock without a limit blocks every later query (SQL-MIG-002)."""
    scripts = ScriptDirectory.from_config(Config(str(_ROOT / "alembic.ini")))
    newer = [
        item for item in scripts.walk_revisions(_RELEASED, "head") if item.revision != _RELEASED
    ]
    unlimited = [item.revision for item in newer if "lock_timeout = '5s'" not in _source(item)]
    assert newer
    assert not unlimited


def _source(revision: Script) -> str:
    """The text of one revision file."""
    return Path(revision.path).read_text(encoding="utf-8")
