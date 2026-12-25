"""Skip, reopen, summary, and confirmation groups. A skip does not register a line."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from auth_support import csrf, database_url
from import_support import _CSV, _EXTRA, _household, _object, _txn_count, _upload
from moneta.models import ImportRow
from staging_support import allocations_of, inbox


def test_skip_and_reopen_leave_the_ledger_unchanged(account: tuple[TestClient, str]) -> None:
    """A skipped row can come back, and neither step registers it."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        _stage(client, created, _CSV.encode())
        row = inbox(client)[0]
        skipped = _skip(client, str(row["id"]))
        assert skipped[0] == 200, skipped[1]
        assert inbox(client)[0]["status"] == "skipped"
        opened = client.post(f"/api/v1/staging/rows/{row['id']}:reopen", headers=csrf(client))
        assert int(opened.status_code) == 200
        assert inbox(client)[0]["status"] == "pending"
        assert _txn_count() == before


def test_the_summary_counts_pending_rows(account: tuple[TestClient, str]) -> None:
    """Pending totals are grouped, and a skipped row drops out of them."""
    with _household(account) as (client, _username, created):
        _stage(client, created, _CSV.encode())
        row = inbox(client)[0]
        sent = client.get("/api/v1/staging/summary", headers=csrf(client))
        body = _object(str(sent.text))
        batches = body["batches"]
        assert isinstance(batches, list)
        assert _batch(batches, str(row["batch_id"])) == 1
        _skip(client, str(row["id"]))
        again = _object(str(client.get("/api/v1/staging/summary", headers=csrf(client)).text))
        later = again["batches"]
        assert isinstance(later, list)
        assert _batch(later, str(row["batch_id"])) == 0


def test_a_confirmation_group_is_registered_together(account: tuple[TestClient, str]) -> None:
    """Confirming one member of a group, naming the rest, registers every pending member."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        _stage(client, created, _EXTRA.encode())
        rows = inbox(client)
        _group(str(rows[0]["id"]), str(rows[1]["id"]))
        together = inbox(client)
        assert {str(row["group_id"]) for row in together} == {str(together[0]["group_id"])}
        sent = _confirm(client, together[0], together[1:])
        assert sent[0] == 200, sent[1]
        assert _txn_count() == before + 2


def _stage(client: TestClient, account_id: str, data: bytes) -> None:
    """Upload a synthetic file."""
    status, text = _upload(client, account_id, data)
    assert status == 201, text


def _skip(client: TestClient, row_id: str) -> tuple[int, str]:
    """Skip one row.

    Returns:
        The status and the body.
    """
    sent = client.post(
        "/api/v1/staging/rows:skip",
        json={"row_ids": [row_id], "reason": "not_ours"},
        headers=csrf(client),
    )
    return int(sent.status_code), str(sent.text)


def _batch(rows: list[object], batch_id: str) -> int:
    """Return the pending count recorded for one batch.

    Returns:
        The count, or zero.
    """
    for item in rows:
        if isinstance(item, dict) and item.get("batch_id") == batch_id:
            count = item.get("count")
            return count if isinstance(count, int) else 0
    return 0


def _confirm(
    client: TestClient, row: dict[str, object], others: list[dict[str, object]]
) -> tuple[int, str]:
    """Confirm one row and its group members with the hashes they currently show.

    Returns:
        The status and the body.
    """
    sent = client.post(
        f"/api/v1/staging/rows/{row['id']}:confirm",
        json={
            "allocations": allocations_of(row),
            "proposal_hash": row["proposal_hash"],
            "members": [
                {"row_id": other["id"], "proposal_hash": other["proposal_hash"]} for other in others
            ],
        },
        headers=csrf(client),
    )
    return int(sent.status_code), str(sent.text)


def _group(first: str, second: str) -> None:
    """Give two inbox rows one confirmation group."""
    shared = uuid4()
    engine = create_engine(database_url())
    with Session(engine) as db:
        stmt = update(ImportRow).where(ImportRow.id.in_((first, second))).values(group_id=shared)
        db.execute(stmt)
        db.commit()
    engine.dispose()
