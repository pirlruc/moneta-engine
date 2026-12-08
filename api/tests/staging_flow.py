"""Inbox actions shared by the review tests."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from auth_support import csrf, database_url
from import_support import _object, _upload
from moneta.models import Account, Allocation, AuditLog, ImportRow, Txn, TxnLink
from staging_support import allocations_of, line_amount, scope_id


def _stage(client: TestClient, account_id: str, data: bytes) -> str:
    """Upload a synthetic file.

    Returns:
        The batch id.
    """
    status, text = _upload(client, account_id, data)
    assert status == 201, text
    return str(_object(text)["id"])


def _pending(client: TestClient, batch_id: str) -> dict[str, object]:
    """Return the first row in a batch that is still awaiting a decision.

    Returns:
        The row.
    """
    for row in _rows(client, batch_id):
        if row.get("status") == "pending":
            return row
    msg = "no pending row"
    raise AssertionError(msg)


def _rows(client: TestClient, batch_id: str) -> list[dict[str, object]]:
    """Return the inbox rows of one batch.

    Returns:
        The row documents.
    """
    sent = client.get(
        "/api/v1/staging/rows",
        params={"batch_id": batch_id, "limit": 50},
        headers=csrf(client),
    )
    body = _object(str(sent.text))
    raw = body.get("items")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _ok(client: TestClient, params: dict[str, object]) -> dict[str, object]:
    """Read one inbox page.

    Returns:
        The JSON object.
    """
    sent = client.get("/api/v1/staging/rows", params=params, headers=csrf(client))
    assert sent.status_code == 200, sent.text
    return _object(str(sent.text))


def _read(client: TestClient, path: str) -> int:
    """Send one read.

    Returns:
        The status code.
    """
    return int(client.get(path, headers=csrf(client)).status_code)


def _post(client: TestClient, path: str, body: dict[str, object] | None) -> int:
    """Send one JSON mutation.

    Returns:
        The status code.
    """
    return int(client.post(path, json=body, headers=csrf(client)).status_code)


def _confirm_body() -> dict[str, object]:
    """A confirm body that names no real proposal.

    Returns:
        The body.
    """
    return {"allocations": [_part()], "proposal_hash": "0" * 64}


def _part() -> dict[str, object]:
    """One allocation the contract accepts.

    Returns:
        The allocation.
    """
    return {
        "scope_code": "joint",
        "category_code": "varias",
        "amount_minor": -1050,
        "source": "manual",
    }


def _bulk_scope(client: TestClient, batch_id: str) -> int:
    """Point one row at an unknown scope and confirm the page.

    Returns:
        The status code.
    """
    row = _pending(client, batch_id)
    parts = allocations_of(row)
    first = parts[0]
    assert isinstance(first, dict)
    changed = dict(first)
    changed["scope_code"] = "nosuch"
    sent = client.patch(
        f"/api/v1/staging/rows/{row['id']}",
        json={"allocations": [changed]},
        headers=csrf(client),
    )
    assert sent.status_code == 200, sent.text
    return _bulk(client, [_pending(client, batch_id)])


def _bulk(client: TestClient, rows: list[dict[str, object]]) -> int:
    """Post a bulk confirm with an empty scope summary.

    Returns:
        The status code.
    """
    sent = client.post(
        "/api/v1/staging:confirm",
        json={
            "items": [{"row_id": row["id"], "proposal_hash": row["proposal_hash"]} for row in rows],
            "attestation": {"by_scope": [], "total_count": len(rows), "total_minor": 0},
        },
        headers=csrf(client),
    )
    return int(sent.status_code)


def _missing(row: dict[str, object]) -> dict[str, object]:
    """Copy a row document onto an id that does not exist.

    Returns:
        The document.
    """
    copied = dict(row)
    copied["id"] = str(uuid4())
    return copied


def _share(first: str, second: str) -> None:
    """Give two inbox rows one confirmation group."""
    engine = create_engine(database_url())
    with Session(engine) as db:
        stmt = update(ImportRow).where(ImportRow.id.in_((first, second))).values(group_id=uuid4())
        db.execute(stmt)
        db.commit()
    engine.dispose()


def _touch(
    client: TestClient,
    batch_id: str,
    row: dict[str, object],
    key: str,
    value: object,
) -> int:
    """Change one field of one row and confirm it.

    Returns:
        The confirm status.
    """
    parts = allocations_of(row)
    first = parts[0]
    assert isinstance(first, dict)
    changed = dict(first)
    changed[key] = value
    sent = client.patch(
        f"/api/v1/staging/rows/{row['id']}",
        json={"allocations": [changed]},
        headers=csrf(client),
    )
    assert sent.status_code == 200, sent.text
    found = [item for item in _rows(client, batch_id) if item["id"] == row["id"]]
    return _confirm(client, found[0])


def _relabel(client: TestClient, batch_id: str, key: str, value: object) -> int:
    """Change one field of the first allocation and confirm it.

    Returns:
        The confirm status.
    """
    row = _rows(client, batch_id)[0]
    parts = allocations_of(row)
    first = parts[0]
    assert isinstance(first, dict)
    changed = dict(first)
    changed[key] = value
    sent = client.patch(
        f"/api/v1/staging/rows/{row['id']}",
        json={"allocations": [changed]},
        headers=csrf(client),
    )
    assert sent.status_code == 200, sent.text
    return _confirm(client, _rows(client, batch_id)[0])


def _send(client: TestClient, row_id: str, parts: list[object], digest: str) -> int:
    """Confirm with the allocations the person was shown.

    Returns:
        The status code.
    """
    sent = client.post(
        f"/api/v1/staging/rows/{row_id}:confirm",
        json={"allocations": parts, "proposal_hash": digest},
        headers=csrf(client),
    )
    return int(sent.status_code)


def _split(client: TestClient, batch_id: str) -> int:
    """Confirm one line as two parts of the same scope.

    Returns:
        The status code.
    """
    row = _rows(client, batch_id)[0]
    parts = allocations_of(row)
    first = parts[0]
    assert isinstance(first, dict)
    amount = line_amount(row)
    left = dict(first)
    right = dict(first)
    left["amount_minor"] = amount // 2
    right["amount_minor"] = amount - (amount // 2)
    sent = client.patch(
        f"/api/v1/staging/rows/{row['id']}",
        json={"allocations": [left, right]},
        headers=csrf(client),
    )
    assert sent.status_code == 200, sent.text
    updated = _rows(client, batch_id)[0]
    found = scope_id(client, str(left["scope_code"]))
    posted = client.post(
        "/api/v1/staging:confirm",
        json={
            "items": [{"row_id": updated["id"], "proposal_hash": updated["proposal_hash"]}],
            "attestation": {
                "by_scope": [{"scope_id": found, "count": 1, "total_minor": amount}],
                "total_count": 1,
                "total_minor": amount,
            },
        },
        headers=csrf(client),
    )
    return int(posted.status_code)


def _confirm(client: TestClient, row: dict[str, object]) -> int:
    """Confirm one row with the hash it currently shows.

    Returns:
        The status code.
    """
    sent = client.post(
        f"/api/v1/staging/rows/{row['id']}:confirm",
        json={"allocations": allocations_of(row), "proposal_hash": row["proposal_hash"]},
        headers=csrf(client),
    )
    return int(sent.status_code)


def _kind(row_id: str, txn_type: str) -> None:
    """Change the staged transaction type."""
    _rewrite(row_id, "parsed", "txn_type", txn_type)


def _set(row_id: str, key: str, value: object) -> None:
    """Replace one stored field. Allocations live on the proposal."""
    document = "proposal" if key == "allocations" else "parsed"
    _rewrite(row_id, document, key, value)


def _rewrite(row_id: str, document: str, key: str, value: object) -> None:
    """Write one JSON field on an inbox row."""
    engine = create_engine(database_url())
    with Session(engine) as db:
        row = db.get(ImportRow, UUID(row_id))
        assert row is not None
        current = row.parsed if document == "parsed" else row.proposal
        stored = dict(current or {})
        stored[key] = value
        if document == "parsed":
            row.parsed = stored
        else:
            row.proposal = stored
        db.commit()
    engine.dispose()


def _cash(client: TestClient) -> str:
    """Create a cash account.

    Returns:
        The account id.
    """
    sent = client.post(
        "/api/v1/accounts",
        json={"name": "Cash", "kind": "cash", "institution": "Home", "currency": "EUR"},
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    return str(_object(str(sent.text))["id"])


def _hide_cash() -> list[str]:
    """Set every cash account aside so this test can refuse a withdrawal.

    Returns:
        The account ids to restore.
    """
    engine = create_engine(database_url())
    with Session(engine) as db:
        found = list(db.scalars(select(Account.id).where(Account.kind == "cash")))
        if found:
            stmt = update(Account).where(Account.id.in_(found)).values(kind="checking")
            db.execute(stmt)
            db.commit()
    engine.dispose()
    return [str(item) for item in found]


def _show_cash(account_ids: list[str]) -> None:
    """Restore the accounts `_hide_cash` set aside."""
    if not account_ids:
        return
    engine = create_engine(database_url())
    with Session(engine) as db:
        stmt = update(Account).where(Account.id.in_(account_ids)).values(kind="cash")
        db.execute(stmt)
        db.commit()
    engine.dispose()


def _drop(account_id: str) -> None:
    """Remove a cash account and the mirror line written on it."""
    engine = create_engine(database_url())
    with Session(engine) as db:
        txn_ids = list(db.scalars(select(Txn.id).where(Txn.account_id == account_id)))
        if txn_ids:
            db.execute(delete(AuditLog).where(AuditLog.entity_id.in_(txn_ids)))
            db.execute(delete(TxnLink).where(TxnLink.from_txn_id.in_(txn_ids)))
            db.execute(delete(TxnLink).where(TxnLink.to_txn_id.in_(txn_ids)))
            db.execute(delete(Allocation).where(Allocation.txn_id.in_(txn_ids)))
            db.execute(delete(Txn).where(Txn.id.in_(txn_ids)))
        db.execute(delete(Account).where(Account.id == account_id))
        db.commit()
    engine.dispose()
