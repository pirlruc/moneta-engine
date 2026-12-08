"""Branches a preview reaches only on a bad document."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from import_support import _household, _object, drop_lines
from ledger_support import register
from moneta.models import Allocation, ReclassifyItem, ReclassifyRun, Txn
from moneta.rules.actor import Actor
from moneta.runs.apply import _lines, _pairs, queue_apply
from moneta.runs.bodies import ApplyBody, RunBody
from moneta.runs.perform import _align, _rederive, _user, _write, perform
from moneta.runs.preview import _version
from moneta.runs.read import read_run
from moneta.runs.revert import _put
from moneta.runs.score import proposed
from moneta_classify.rule_eval import compile_ruleset
from reclassify_support import accept, preview, queued_job, rule, scope_of, window
from rule_lifecycle_support import _category
from test_worker import _db

_WHEN = datetime(2026, 6, 1, 12, tzinfo=UTC)


def test_a_missing_account_proposes_nothing() -> None:
    """A line whose account is gone is left unchanged."""
    with _db() as db:
        assert proposed(db, Txn(account_id=uuid4()), compile_ruleset(())) is None
        body = RunBody.model_validate(_bare(str(uuid4())))
        assert _version(db, body) is None
        assert not _pairs(db, [{"scope_code": "nosuch", "amount_minor": -1}])
        drop_lines(db, [])


def test_a_missing_document_is_refused() -> None:
    """A preview, a line, and a part that are not stored are refused."""
    with _db() as db:
        assert read_run(db, uuid4()).status == 404
        refused = queue_apply(db, Actor(uuid4(), _WHEN), uuid4(), ApplyBody(), "hash")
        assert refused.status == 404
        _absent(db)


def _absent(db: DbSession) -> None:
    """A missing line cannot be written or restored."""
    with pytest.raises(ValueError):
        _put(db, uuid4(), [], _WHEN)
    run = ReclassifyRun(
        kind="rule",
        ruleset_version=1,
        filter={},
        status="applying",
        counts={},
        result_hash=b"x",
        created_by=uuid4(),
    )
    item = ReclassifyItem(run_id=uuid4(), txn_id=uuid4(), before={}, after={}, applied=False)
    with pytest.raises(ValueError):
        _write(db, run, item, uuid4(), _WHEN)


def test_a_missing_run_is_refused() -> None:
    """The worker refuses a payload that names no preview."""
    with _db() as db, pytest.raises(ValueError):
        perform(db, queued_job("apply_reclassify_run", {"run_id": str(uuid4())}, _WHEN), _WHEN)


def test_a_bad_part_is_refused(account: tuple[TestClient, str]) -> None:
    """A preview whose stored parts no longer resolve is not written."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        opened = _opened(client, account_id, txn_id)
        status, text = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert status == 202, text
        _skip(opened[0])
        _spoil(opened[0])
        _fail(opened[0], txn_id)


def _opened(client: TestClient, account_id: str, txn_id: str) -> tuple[str, str]:
    """Preview one label change.

    Returns:
        The run id and the hash.
    """
    code, _category_id = _category(client)
    rule_id = rule(client, code, scope_of(txn_id), None)
    status, text = preview(client, window(rule_id, account_id))
    assert status == 201, text
    found = _object(text)
    return str(found["id"]), str(found["result_hash"])


def _skip(run_id: str) -> None:
    """Apply a selection that does not include the previewed line."""
    with _db() as db:
        payload: dict[str, object] = {"run_id": run_id, "txn_ids": str(uuid4())}
        perform(db, queued_job("apply_reclassify_run", payload, _WHEN), _WHEN)


def _spoil(run_id: str) -> None:
    """Replace the proposed parts with codes that do not resolve."""
    with _db() as db:
        stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == UUID(run_id))
        item = db.scalars(stmt).first()
        assert item is not None
        item.after = {"parts": [_bad()], "scope_change": False}


def _fail(run_id: str, txn_id: str) -> None:
    """Write the spoiled preview and the empty-parent paths."""
    payload: dict[str, object] = {"run_id": run_id, "txn_ids": txn_id}
    with _db() as db:
        _raise(db, payload)
        run = db.get(ReclassifyRun, UUID(run_id))
        assert run is not None
        assert _user({}, run) == run.created_by
        assert _lines(db, run.id, set()) == ([], [])
        _gap(db, UUID(txn_id))


def _raise(db: DbSession, payload: dict[str, object]) -> None:
    """The spoiled preview cannot be written."""
    with pytest.raises(ValueError):
        perform(db, queued_job("apply_reclassify_run", payload, _WHEN), _WHEN)


def _gap(db: DbSession, txn_id: UUID) -> None:
    """Copy a fee when the parent or the child is missing."""
    stmt = select(Allocation).where(Allocation.txn_id == txn_id)
    row = db.scalars(stmt).first()
    assert row is not None
    _align(db, uuid4(), row, _WHEN)
    db.execute(delete(Allocation).where(Allocation.txn_id == txn_id))
    _rederive(db, txn_id, _WHEN)
    with pytest.raises(ValueError):
        _put(db, txn_id, [_bad()], _WHEN)


def _bad() -> dict[str, object]:
    """A part whose codes are not in the catalogue.

    Returns:
        The part.
    """
    return {
        "scope_code": "nosuch",
        "category_code": "nope",
        "amount_minor": -1050,
        "source": "rule",
        "subcategory_code": "",
    }


def _bare(rule_id: str) -> dict[str, object]:
    """A preview body for a rule that is not stored.

    Returns:
        The body.
    """
    return {
        "kind": "rule",
        "rule_id": rule_id,
        "filter": {"from": "2024-01-01", "to": "2024-01-02"},
    }
