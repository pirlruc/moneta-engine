"""An edit of a registered line and a revert of its file do not pass each other."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url
from concurrency_support import Rival
from import_support import _household
from ledger_support import call
from moneta.ledger.edit import edit_notes
from moneta.staging.revert import Reverted, revert_batch
from revert_support import confirmed, lines_of, upload

_LATER = datetime(2030, 1, 1, tzinfo=UTC) + timedelta(days=1)


@dataclass(frozen=True)
class Registered:
    """One confirmed line and its file."""

    batch_id: UUID
    txn_id: UUID
    user_id: UUID

    def revert(self, db: DbSession) -> object:
        """Revert the file without force.

        Returns:
            The outcome.
        """
        return revert_batch(db, self.batch_id, force=False, now=_LATER)

    def edit(self, db: DbSession) -> object:
        """Write a note on the line.

        Returns:
            The response status.
        """
        return edit_notes(db, self.txn_id, "nota", self.user_id, _LATER).status


def test_a_revert_waits_for_an_edit_and_refuses(account: tuple[TestClient, str]) -> None:
    """The edit that was in flight is seen."""
    with _registered(account) as line:
        rival = _while(line.edit, line.revert)
        assert rival.blocked
        assert rival.join() == "edited"


def test_an_edit_waits_for_a_revert_and_finds_nothing(account: tuple[TestClient, str]) -> None:
    """The line is gone, and the person is told so."""
    with _registered(account) as line:
        rival = _while(line.revert, line.edit)
        assert rival.blocked
        assert rival.join() == 404


def test_the_revert_of_a_missing_batch_says_so(account: tuple[TestClient, str]) -> None:
    """A second revert of one batch changes nothing."""
    with _household(account) as (client, _, account_id):
        batch_id = upload(client, account_id)
        for _ in range(2):
            status, text = call(client, "POST", f"/api/v1/imports/{batch_id}:revert")
            assert status == 200, text
        with _session() as db:
            assert revert_batch(db, UUID(account_id), force=False, now=_LATER) == "missing"
            assert revert_batch(db, UUID(batch_id), force=False, now=_LATER) == Reverted()


def _while(first: Callable[[DbSession], object], second: Callable[[DbSession], object]) -> Rival:
    """Act, let another connection try the second action, then commit.

    Returns:
        The other connection, to be joined.
    """
    with _session() as db:
        first(db)
        db.flush()
        rival = Rival(second)
        db.commit()
    return rival


@contextmanager
def _session() -> Iterator[DbSession]:
    """A session on the test database."""
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        yield db
    engine.dispose()


@contextmanager
def _registered(account: tuple[TestClient, str]) -> Iterator[Registered]:
    """A confirmed line, removed afterwards."""
    with _household(account) as (client, _, account_id):
        batch_id = upload(client, account_id)
        assert confirmed(client, batch_id) == 200
        made = lines_of(account_id)[0]
        yield Registered(UUID(batch_id), made.id, made.confirmed_by)
