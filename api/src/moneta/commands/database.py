"""`db upgrade` and `db check`, and the connection every command starts with."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from pydantic import ValidationError
from sqlalchemy import Engine, create_engine

from moneta import schema
from moneta.commands import CONFIGURATION, OK, PENDING, UNAVAILABLE, USAGE, Refused
from moneta.jobs.stop import Interrupted, Stop, listening
from moneta.settings import DatabaseSettings

_GRACE = 20.0


def settings_of[Loaded: DatabaseSettings](load: Callable[[], Loaded]) -> Loaded:
    """Read settings, and name the fields that are missing or invalid. No value is printed.

    Args:
        load: What builds the settings from the environment.

    Returns:
        The settings.

    Raises:
        Refused: A setting is missing or invalid.
    """
    try:
        return load()
    except ValidationError as error:
        names = sorted({str(item["loc"][0]) for item in error.errors() if item["loc"]})
        raise Refused(CONFIGURATION, f"configuration_invalid {' '.join(names)}") from None


def database_settings() -> DatabaseSettings:
    """Read the one setting these commands need.

    Returns:
        The settings.
    """
    return settings_of(DatabaseSettings)


@contextmanager
def at_head(url: str) -> Iterator[Engine]:
    """Open the database for a command that needs the newest schema.

    Args:
        url: The database.

    Yields:
        The engine.

    Raises:
        Refused: Migrations are pending.
    """
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    try:
        with engine.connect() as connection:
            revision = schema.current(connection)
        if revision != schema.head():
            raise Refused(PENDING, "migrations_pending")
        yield engine
    finally:
        engine.dispose()


def run(args: tuple[str, ...]) -> int:
    """Run `db upgrade` or `db check`.

    Returns:
        Zero when the database is at head.

    Raises:
        Refused: The command is not one of the two.
    """
    actions: dict[tuple[str, ...], Callable[[], int]] = {("upgrade",): upgrade, ("check",): check}
    action = actions.get(args)
    if action is None:
        raise Refused(USAGE, "db takes upgrade or check, and nothing else")
    return action()


def upgrade() -> int:
    """Apply the pending revisions.

    Returns:
        Zero when the database is at head.

    Raises:
        Refused: Another upgrade holds the lock.
    """
    url = database_settings().database_url
    stop = Stop()
    try:
        with listening(stop, _GRACE):
            schema.upgrade(url, stop)
    except Interrupted:
        raise Refused(UNAVAILABLE, "upgrade_interrupted") from None
    except schema.UpgradeLocked:
        raise Refused(UNAVAILABLE, "upgrade_locked") from None
    print(f"at_head {schema.head()}")
    return OK


def check() -> int:
    """Say whether the database is at head. A pending database is refused with status 6.

    Returns:
        Zero when it is at head.
    """
    with at_head(database_settings().database_url):
        print(f"at_head {schema.head()}")
    return OK
