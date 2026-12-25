"""A second connection for worker tests, and helpers for jobs. Synthetic rows only.

The order between two connections is fixed by what the database reports, not by the clock: the
first one goes on only when the second has finished or is waiting for a lock.
"""

import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import Engine, create_engine, delete, func, select, text
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url
from moneta.jobs import loop as looping
from moneta.jobs.queue import enqueue
from moneta.models import Job, Setting

_WAITING = text(
    "SELECT count(*) FROM pg_stat_activity WHERE pid = :pid AND wait_event_type = 'Lock'"
)
_SETTINGS = ("confirmations_since_retrain", "worker.nightly_last", "worker-test-marker")
_DEADLINE = 10.0
# After 03:00, with the night already recorded, so a loop queues nothing of its own.
NOW = datetime(2024, 7, 1, 12, tzinfo=UTC)


class Rival:
    """One action on its own connection, committed when it returns."""

    def __init__(self, action: Callable[[DbSession], object]) -> None:
        """Start the action and wait until it finishes or a lock stops it."""
        self.blocked = False
        self._pid = 0
        self._ready = threading.Event()
        self._engine = create_engine(database_url())
        pool = ThreadPoolExecutor(max_workers=1)
        self._outcome = pool.submit(self._run, action)
        pool.shutdown(wait=False)
        self._watch()

    def join(self) -> object:
        """Wait for the action after the first connection has let go.

        Returns:
            What the action returned. What it raised is raised here.
        """
        result = self._outcome.result(_DEADLINE)
        self._engine.dispose()
        return result

    def _run(self, action: Callable[[DbSession], object]) -> object:
        """Act on a new connection. The process number is published first.

        Returns:
            What the action returned.
        """
        try:
            with DbSession(self._engine) as db:
                self._pid = int(db.scalar(select(func.pg_backend_pid())) or 0)
                self._ready.set()
                result = action(db)
                db.commit()
            return result
        finally:
            self._ready.set()

    def _watch(self) -> None:
        """Return once the action is over or waits for a lock."""
        assert self._ready.wait(_DEADLINE)
        watcher = create_engine(database_url(), isolation_level="AUTOCOMMIT")
        with watcher.connect() as connection:
            for _look in range(100_000):
                if self._outcome.done() or self.blocked:
                    break
                self.blocked = bool(connection.scalar(_WAITING, {"pid": self._pid}))
        watcher.dispose()


def wipe_jobs() -> None:
    """Remove every job and the settings the worker tests write."""
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        db.execute(delete(Job))
        db.execute(delete(Setting).where(Setting.key.in_(_SETTINGS)))
        db.commit()
    engine.dispose()


def read_job(job_id: UUID) -> Job:
    """Read one job as committed.

    Returns:
        The detached job.
    """
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        found = db.get(Job, job_id)
        assert found is not None
        db.expunge(found)
    engine.dispose()
    return found


@pytest.fixture(name="engine")
def idle_engine() -> Iterator[Engine]:
    """An empty queue whose night has run."""
    wipe_jobs()
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        db.add(Setting(key="worker.nightly_last", value=NOW.date().isoformat()))
        db.commit()
    yield engine
    engine.dispose()
    wipe_jobs()


def loop_options(
    folder: Path,
    act: looping.Act | None,
    now: datetime = NOW,
    grace: float = 20.0,
) -> looping.Options:
    """Options for one test loop."""
    return looping.Options(
        act=act, clock=lambda: now, health=folder / "alive", pause=0.01, grace=grace
    )


def queued_retrain(engine: Engine, reason: str, when: datetime = NOW) -> UUID:
    """Queue one retrain.

    Returns:
        The job id.
    """
    with DbSession(engine) as db:
        job_id = enqueue(db, "retrain_model", {"reason": reason}, when).id
        db.commit()
    return job_id
