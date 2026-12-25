"""A second database connection that acts while the first one holds its transaction.

The order is fixed by what the database reports, not by the clock: the first connection goes on
only when the second one has either finished or is waiting for a lock.
"""

import threading
import time
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import Integer, create_engine, func, select, text
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url
from moneta.models import AppUser, ImportRow

_WAITING = text("SELECT 1 FROM pg_stat_activity WHERE pid = :pid AND wait_event_type = 'Lock'")
_DEADLINE = 10.0


class Rival:
    """One action on its own connection, committed when it returns."""

    def __init__(self, action: Callable[[DbSession], object]) -> None:
        """Start the action and wait until it finishes or a lock stops it."""
        self.result: object = None
        self.failure: BaseException | None = None
        self.blocked = False
        self._pid = 0
        self._ready = threading.Event()
        self._engine = create_engine(database_url())
        self._thread = threading.Thread(target=self._run, args=(action,))
        self._thread.start()
        self._watch()

    def join(self) -> object:
        """Wait for the action after the first connection has let go.

        Returns:
            What the action returned.

        Raises:
            BaseException: Whatever the action raised.
        """
        self._thread.join(_DEADLINE)
        assert not self._thread.is_alive(), "the second connection never finished"
        self._engine.dispose()
        if self.failure is not None:
            raise self.failure
        return self.result

    def _run(self, action: Callable[[DbSession], object]) -> None:
        """Act on a new connection. The process number is published first."""
        try:
            with DbSession(self._engine) as db:
                self._pid = int(db.scalar(select(func.pg_backend_pid(type_=Integer))) or 0)
                self._ready.set()
                self.result = action(db)
                db.commit()
        except BaseException as exc:  # handed to the test thread by join
            self.failure = exc
        finally:
            self._ready.set()

    def _watch(self) -> None:
        """Return once the action is over or waits for a lock."""
        assert self._ready.wait(_DEADLINE)
        limit = time.monotonic() + _DEADLINE
        watcher = create_engine(database_url(), isolation_level="AUTOCOMMIT")
        with watcher.connect() as connection:
            while self._thread.is_alive() and not self.blocked:
                found = connection.execute(_WAITING, {"pid": self._pid}).first()
                self.blocked = found is not None
                assert time.monotonic() < limit, "the second connection neither waited nor ended"
        watcher.dispose()


def user_id(username: str) -> UUID:
    """Return the id of the signed-in person."""
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        found = db.scalars(select(AppUser.id).where(AppUser.username == username)).one()
    engine.dispose()
    return found


def row(row_id: UUID) -> ImportRow:
    """Read one inbox row as committed."""
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        found = db.get(ImportRow, row_id)
        assert found is not None
        db.expunge(found)
    engine.dispose()
    return found
