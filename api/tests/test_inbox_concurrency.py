"""Two connections change one inbox. Each case ends in one consistent result."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url
from concurrency_support import Rival, row, user_id
from import_support import _CSV, _household, _txn_count_for
from ledger_support import call
from moneta.jobs import refresh
from moneta.locks import lock_account
from moneta.models import ImportBatch, Txn
from moneta.staging.bodies import ConfirmBody, ProposalEdit, SkipBody
from moneta.staging.confirm import confirm_one
from moneta.staging.inbox import edit_row, skip_rows
from moneta.staging.ledger import Verdict
from moneta.staging.revert import Reverted, revert_batch
from moneta_classify.pipeline_types import PipelineLine, PipelineProposal
from rule_lifecycle_support import _rule
from staging_flow import _pending, _stage
from staging_support import allocations_of

_NOW = datetime(2026, 6, 1, tzinfo=UTC)


class Inbox:
    """One staged line, and the person who decides about it."""

    def __init__(self, client: TestClient, username: str, account_id: str) -> None:
        """Stage the single-line file."""
        self.account_id = account_id
        self.batch_id = UUID(_stage(client, account_id, _CSV.encode()))
        shown = _pending(client, str(self.batch_id))
        self.row_id = UUID(str(shown["id"]))
        self.parts = allocations_of(shown)
        self.digest = str(shown["proposal_hash"])
        self.user = user_id(username)
        self.client = client

    def confirm(self, db: DbSession) -> Verdict:
        """Confirm the line as first shown.

        Returns:
            The verdict.
        """
        body = ConfirmBody.model_validate({"allocations": self.parts, "proposal_hash": self.digest})
        return confirm_one(db, self.row_id, body, self.user, _NOW)

    def set_aside(self, db: DbSession) -> Verdict:
        """Set the line aside.

        Returns:
            The verdict.
        """
        body = SkipBody(row_ids=[self.row_id], reason="other")
        return skip_rows(db, body, self.user, _NOW)

    def edit(self, db: DbSession) -> Verdict:
        """Move the line to another category.

        Returns:
            The verdict.
        """
        part = dict(_first(self.parts))
        part["category_code"] = "saude"
        return edit_row(db, self.row_id, ProposalEdit.model_validate({"allocations": [part]}))

    def add_rule(self) -> None:
        """Save a rule, so that a refresh has something new to say."""
        status, text = call(self.client, "POST", "/api/v1/rules", _rule(f"regra {self.batch_id}"))
        assert status == 201, text


@contextmanager
def _inbox(account: tuple[TestClient, str]) -> Iterator[Inbox]:
    """A staged line that is removed afterwards."""
    with _household(account) as (client, username, account_id):
        yield Inbox(client, username, account_id)


def test_an_edit_during_a_refresh_survives(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The refresh computed before the edit, and must not write over it."""
    with _inbox(account) as inbox:
        inbox.add_rule()
        rival = _during_refresh(monkeypatch, inbox, inbox.edit)
        assert rival == 0
        stored = row(inbox.row_id)
        assert stored.edited
        assert _category(stored.proposal) == "saude"


def test_a_confirm_during_a_refresh_keeps_what_was_confirmed(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stored proposal stays equal to the registered line."""
    with _inbox(account) as inbox:
        inbox.add_rule()
        rival = _during_refresh(monkeypatch, inbox, inbox.confirm)
        assert rival == 0
        stored = row(inbox.row_id)
        assert stored.status == "confirmed"
        assert stored.proposal_hash is not None
        assert stored.proposal_hash.hex() == inbox.digest


def test_a_revert_during_a_refresh_ends_without_rows(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rows are gone, and the refresh writes none."""
    with _inbox(account) as inbox:
        inbox.add_rule()

        def revert(db: DbSession) -> object:
            return revert_batch(db, inbox.batch_id, force=False, now=_NOW)

        assert _during_refresh(monkeypatch, inbox, revert) == 0


def test_a_skip_waits_for_a_confirm(account: tuple[TestClient, str]) -> None:
    """A registered line is never left as a skipped row."""
    with _inbox(account) as inbox:
        rival = _while_confirming(inbox, inbox.set_aside)
        assert rival.blocked
        assert _code(rival.join()) == "conflict"
        assert row(inbox.row_id).status == "confirmed"
        assert _txn_count_for(inbox.account_id) == 1


def test_an_edit_waits_for_a_confirm(account: tuple[TestClient, str]) -> None:
    """A confirmed row is not edited afterwards."""
    with _inbox(account) as inbox:
        rival = _while_confirming(inbox, inbox.edit)
        assert rival.blocked
        assert _code(rival.join()) == "conflict"
        stored = row(inbox.row_id)
        assert not stored.edited
        assert _category(stored.proposal) != "saude"


def test_a_confirm_waits_for_a_skip(account: tuple[TestClient, str]) -> None:
    """The line the person set aside is not registered by a second request."""
    with _inbox(account) as inbox:
        engine = create_engine(database_url())
        with DbSession(engine) as db:
            assert inbox.set_aside(db).code is None
            db.flush()
            rival = Rival(inbox.confirm)
            db.commit()
        engine.dispose()
        assert rival.blocked
        assert _code(rival.join()) == "conflict"
        assert _txn_count_for(inbox.account_id) == 0


def test_a_revert_waits_for_a_confirm(account: tuple[TestClient, str]) -> None:
    """A reverted batch keeps no registered line."""
    with _inbox(account) as inbox:

        def revert(db: DbSession) -> object:
            return revert_batch(db, inbox.batch_id, force=False, now=_NOW)

        rival = _while_confirming(inbox, revert)
        assert rival.blocked
        assert rival.join() == Reverted()
        assert _registered(inbox.batch_id) == ("reverted", 0)


def test_a_revert_waits_for_an_upload(account: tuple[TestClient, str]) -> None:
    """An upload holds the account while it compares a file with what is registered."""
    with _inbox(account) as inbox:

        def revert(db: DbSession) -> object:
            return revert_batch(db, inbox.batch_id, force=False, now=_NOW)

        engine = create_engine(database_url())
        with DbSession(engine) as db:
            assert lock_account(db, UUID(inbox.account_id)) is not None
            rival = Rival(revert)
            db.commit()
        engine.dispose()
        assert rival.blocked
        assert rival.join() == Reverted()


def _while_confirming(inbox: Inbox, action: Callable[[DbSession], object]) -> Rival:
    """Confirm, let another connection try, then commit the confirm.

    Returns:
        The other connection, to be joined.
    """
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        assert inbox.confirm(db).code is None
        db.flush()
        rival = Rival(action)
        db.commit()
    engine.dispose()
    return rival


def _during_refresh(
    monkeypatch: pytest.MonkeyPatch,
    inbox: Inbox,
    action: Callable[[DbSession], object],
) -> int | None:
    """Run another connection after the refresh has computed and before it writes.

    Returns:
        How many rows the refresh rewrote.
    """
    computed = refresh._score

    def score_then_act(
        db: DbSession, lines: tuple[PipelineLine, ...]
    ) -> dict[str, PipelineProposal]:
        found = computed(db, lines)
        rival = Rival(action)
        assert not rival.blocked, "the refresh held a lock while it computed"
        rival.join()
        return found

    monkeypatch.setattr(refresh, "_score", score_then_act)
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        updated = refresh.refresh_batch(db, inbox.batch_id)
        db.commit()
    engine.dispose()
    return updated


def _registered(batch_id: UUID) -> tuple[str, int]:
    """The batch status and how many lines carry the batch."""
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        batch = db.get(ImportBatch, batch_id)
        assert batch is not None
        lines = len(list(db.scalars(select(Txn.id).where(Txn.batch_id == batch_id))))
        status = batch.status
    engine.dispose()
    return status, lines


def _first(parts: list[object]) -> dict[str, object]:
    """The first allocation document."""
    part = parts[0]
    assert isinstance(part, dict)
    return part


def _category(proposal: dict[str, object] | None) -> object:
    """The category the stored proposal names."""
    assert proposal is not None
    parts = proposal["allocations"]
    assert isinstance(parts, list)
    return _first(parts).get("category_code")


def _code(verdict: object) -> str | None:
    """The refusal of a verdict."""
    assert isinstance(verdict, Verdict)
    return verdict.code
