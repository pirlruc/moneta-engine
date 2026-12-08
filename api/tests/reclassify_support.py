"""Helpers for reclassify previews. Synthetic rows only."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from auth_support import csrf
from import_support import _object
from ledger_support import call, register
from moneta.jobs.worker import retrain_job
from moneta.models import Allocation, Category, Job, Scope
from rule_lifecycle_support import _category
from test_worker import _db

_WHEN = datetime(2026, 6, 1, 12, tzinfo=UTC)


def preview(client: TestClient, body: dict[str, object]) -> tuple[int, str]:
    """Open a preview.

    Returns:
        The status and the body.
    """
    return call(client, "POST", "/api/v1/reclassify-runs", body)


def rule(client: TestClient, category: str, scope: str, sub: str | None) -> str:
    """Save one classify rule for the synthetic merchant.

    Returns:
        The rule id.
    """
    action: dict[str, object] = {
        "type": "classify",
        "scope_code": scope,
        "category_code": category,
        "tags": [],
    }
    if sub is not None:
        action["subcategory_code"] = sub
    status, text = call(client, "POST", "/api/v1/rules", _document(action))
    assert status == 201, text
    return str(_object(text)["id"])


def window(rule_id: str | None, account_id: str, *, manual: bool = False) -> dict[str, object]:
    """A one-year preview of one account.

    Returns:
        The request body.
    """
    chosen: dict[str, object] = {
        "from": "2024-01-01",
        "to": "2024-12-31",
        "account_ids": [account_id],
        "include_manual": manual,
    }
    body: dict[str, object] = {"kind": "rule", "filter": chosen}
    if rule_id is not None:
        body["rule_id"] = rule_id
    return body


def accept(
    client: TestClient,
    run_id: str,
    digest: str,
    payload: dict[str, object],
) -> tuple[int, str]:
    """Apply a preview with If-Match.

    Returns:
        The status and the body.
    """
    headers = csrf(client)
    headers["If-Match"] = f'"{digest}"'
    sent = client.post(f"/api/v1/reclassify-runs/{run_id}:apply", json=payload, headers=headers)
    return int(sent.status_code), str(sent.text)


def opened_run(client: TestClient, account_id: str) -> str:
    """Preview one joint rule against one registered line.

    Returns:
        The run id.
    """
    register(client, account_id)
    code, _category_id = _category(client)
    rule_id = rule(client, code, "joint", None)
    status, text = preview(client, window(rule_id, account_id))
    assert status == 201, text
    return str(_object(text)["id"])


def queued_job(kind: str, payload: dict[str, object], when: datetime) -> Job:
    """Build a job row. The caller decides whether to insert it.

    Returns:
        The job.
    """
    return Job(
        kind=kind,
        payload=payload,
        status="queued",
        attempts=0,
        max_attempts=3,
        run_after=when,
    )


def perform(run_id: str) -> None:
    """Run the queued apply for one preview."""
    with _db() as db:
        stmt = select(Job).where(Job.kind == "apply_reclassify_run", Job.status == "queued")
        found = [row for row in db.scalars(stmt) if row.payload.get("run_id") == run_id]
        assert len(found) == 1
        retrain_job(db, found[0], _WHEN)


def scope_of(txn_id: str) -> str:
    """Return the scope code of the first part.

    Returns:
        The code.
    """
    with _db() as db:
        row = db.scalars(select(Allocation).where(Allocation.txn_id == UUID(txn_id))).first()
        assert row is not None
        scope = db.get(Scope, row.scope_id)
        assert scope is not None
        return scope.code


def label(txn_id: str) -> str:
    """Return the category code of the first part.

    Returns:
        The code.
    """
    with _db() as db:
        row = db.scalars(select(Allocation).where(Allocation.txn_id == UUID(txn_id))).first()
        assert row is not None
        category = db.get(Category, row.category_id)
        assert category is not None
        return category.code


def _document(action: dict[str, object]) -> dict[str, object]:
    """A rule document. The name is unique.

    Returns:
        The request body.
    """
    return {
        "name": f"regra {uuid4().hex[:8]}",
        "description": None,
        "match": {"all": [{"field": "description", "op": "contains", "value": "LOJA TESTE"}]},
        "action": action,
        "enabled": True,
    }
