"""The revision of the database, and the one way to upgrade it from the installed code."""

import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, func, select

from moneta.advisory_keys import UPGRADE
from moneta.jobs.stop import Stop

_MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


class UpgradeLocked(Exception):
    """Another process kept the upgrade lock for the whole wait."""


def alembic_config() -> Config:
    """Build the Alembic configuration. The image has no `alembic.ini`.

    Returns:
        A configuration that names the installed revisions.
    """
    config = Config()
    config.set_main_option("script_location", str(_MIGRATIONS))
    return config


def head() -> str | None:
    """Return the newest revision of the installed code."""
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current(connection: Connection) -> str | None:
    """Return the revision of the database, or None when it has none."""
    return MigrationContext.configure(connection).get_current_revision()


def upgrade(url: str, stop: Stop, wait: float = 60.0) -> None:
    """Upgrade to the newest revision, one runner at a time.

    The lock sits on a connection of its own that is never in a transaction. A runner asks for
    it again and again and never waits inside the database: a waiting statement keeps a
    snapshot, a concurrent index build waits for that snapshot, and the two would deadlock.

    Args:
        url: The database.
        stop: A stop ends the wait for the lock.
        wait: The seconds to keep asking. When they run out, or a stop comes, while another
            runner holds the lock, `UpgradeLocked` is raised.
    """
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as guard:
            _take(guard, stop, wait)
            try:
                _apply(engine.connect())
            finally:
                guard.scalar(select(func.pg_advisory_unlock(UPGRADE)))
    finally:
        engine.dispose()


def _take(guard: Connection, stop: Stop, wait: float) -> None:
    """Ask for the lock until it is free.

    Raises:
        UpgradeLocked: The wait ran out, or a stop was asked for.
    """
    end = time.monotonic() + wait
    while not guard.scalar(select(func.pg_try_advisory_lock(UPGRADE))):
        if stop.requested or time.monotonic() >= end:
            raise UpgradeLocked
        stop.wait(0.5)


def _apply(connection: Connection) -> None:
    """Run the revisions on this connection, and close it."""
    config = alembic_config()
    config.attributes["connection"] = connection
    with connection:
        command.upgrade(config, "head")
