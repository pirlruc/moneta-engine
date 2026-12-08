"""Confirming a staged row is what registers it."""

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _CSV, _EXTRA, _household, _object, _txn_count, _upload
from staging_support import allocations_of, inbox, line_amount, scope_id


def test_confirm_registers_the_line_and_a_stale_hash_does_not(
    account: tuple[TestClient, str],
) -> None:
    """The stored hash registers one line. A different hash leaves the ledger alone."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        _upload_one(client, created)
        row = inbox(client)[0]
        stale = _confirm(client, row, "0" * 64)
        assert stale[0] == 409
        assert _code(stale[1]) == "proposal_changed"
        assert _txn_count() == before
        confirmed = _confirm(client, row, str(row["proposal_hash"]))
        assert confirmed[0] == 200, confirmed[1]
        assert _txn_count() == before + 1
        assert _confirm(client, row, str(row["proposal_hash"]))[0] == 409


def test_an_unknown_scope_is_refused(account: tuple[TestClient, str]) -> None:
    """A proposal that names no scope does not register the line."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        _upload_one(client, created)
        row = inbox(client)[0]
        edited = _replace_scope(client, row, "nosuch")
        assert edited[0] == 200, edited[1]
        fresh = inbox(client)[0]
        refused = _confirm(client, fresh, str(fresh["proposal_hash"]))
        assert refused[0] == 422
        assert _code(refused[1]) == "scope_required"
        assert _txn_count() == before


def test_bulk_confirm_checks_the_attestation(account: tuple[TestClient, str]) -> None:
    """The server recomputes the per-scope summary and refuses a different one."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        _upload_file(client, created, _EXTRA.encode())
        rows = inbox(client)
        assert len(rows) == 2
        wrong = _bulk(client, rows, total=0)
        assert wrong[0] == 409
        assert _code(wrong[1]) == "attestation_mismatch"
        assert _txn_count() == before
        sent = _bulk(client, rows, total=sum(line_amount(row) for row in rows))
        assert sent[0] == 200, sent[1]
        assert _txn_count() == before + 2


def _upload_one(client: TestClient, account_id: str) -> None:
    """Stage the single-line file."""
    _upload_file(client, account_id, _CSV.encode())


def _upload_file(client: TestClient, account_id: str, data: bytes) -> None:
    """Stage a file."""
    status, text = _upload(client, account_id, data)
    assert status == 201, text


def _confirm(client: TestClient, row: dict[str, object], digest: str) -> tuple[int, str]:
    """Post one confirmation.

    Returns:
        The status and the body.
    """
    sent = client.post(
        f"/api/v1/staging/rows/{row['id']}:confirm",
        json={"allocations": allocations_of(row), "proposal_hash": digest},
        headers=csrf(client),
    )
    return int(sent.status_code), str(sent.text)


def _replace_scope(client: TestClient, row: dict[str, object], code: str) -> tuple[int, str]:
    """Point the proposal at another scope code.

    Returns:
        The status and the body.
    """
    parts = allocations_of(row)
    first = parts[0]
    assert isinstance(first, dict)
    changed = dict(first)
    changed["scope_code"] = code
    sent = client.patch(
        f"/api/v1/staging/rows/{row['id']}",
        json={"allocations": [changed]},
        headers=csrf(client),
    )
    return int(sent.status_code), str(sent.text)


def _bulk(client: TestClient, rows: list[dict[str, object]], total: int) -> tuple[int, str]:
    """Confirm the page with one scope total.

    Returns:
        The status and the body.
    """
    first = allocations_of(rows[0])[0]
    assert isinstance(first, dict)
    found = scope_id(client, str(first["scope_code"]))
    sent = client.post(
        "/api/v1/staging:confirm",
        json={
            "items": [{"row_id": row["id"], "proposal_hash": row["proposal_hash"]} for row in rows],
            "attestation": {
                "by_scope": [{"scope_id": found, "count": len(rows), "total_minor": total}],
                "total_count": len(rows),
                "total_minor": total,
            },
        },
        headers=csrf(client),
    )
    return int(sent.status_code), str(sent.text)


def _code(text: str) -> str:
    """Read a problem code.

    Returns:
        The code, or an empty string.
    """
    raw = _object(text).get("code")
    return raw if isinstance(raw, str) else ""
