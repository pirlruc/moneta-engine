"""Refusals and inbox filters. A refusal does not register a line."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _CSV, _EXTRA, _household, _txn_count
from staging_flow import (
    _confirm_body,
    _ok,
    _post,
    _read,
    _rows,
    _stage,
)
from staging_support import allocations_of, scope_id


def test_an_anonymous_reader_is_refused(account: tuple[TestClient, str]) -> None:
    """The inbox is not public."""
    client, _username = account
    listed = client.get("/api/v1/staging/rows")
    counted = client.get("/api/v1/staging/summary")
    assert listed.status_code == 401
    assert counted.status_code == 401


def test_filters_and_a_short_page(account: tuple[TestClient, str]) -> None:
    """A list can filter, and the cursor is the last id of the page window."""
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _EXTRA.encode())
        _ok(client, {"batch_id": batch, "status": "pending", "confidence_band": "low"})
        _ok(client, {"account_ids": [created], "is_default_scope": "true", "q": "LOJA"})
        _ok(
            client,
            {
                "is_default_scope": "false",
                "possible_duplicate": "true",
                "scope_ids": [scope_id(client, "joint")],
            },
        )
        page = _ok(client, {"limit": 1})
        assert page.get("next_cursor")
        followed = _ok(client, {"cursor": page["next_cursor"], "limit": 1})
        assert "items" in followed


def test_a_bad_cursor_and_missing_rows_are_refused(account: tuple[TestClient, str]) -> None:
    """An unknown row and a bad cursor do not change the ledger."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        _stage(client, created, _CSV.encode())
        missing = str(uuid4())
        assert _read(client, "/api/v1/staging/rows?cursor=not-a-cursor") == 422
        assert _post(client, f"/api/v1/staging/rows/{missing}:confirm", _confirm_body()) == 404
        skipped: dict[str, object] = {"row_ids": [missing], "reason": "other"}
        assert _post(client, "/api/v1/staging/rows:skip", skipped) == 404
        assert _post(client, f"/api/v1/staging/rows/{missing}:reopen", None) == 404
        assert _txn_count() == before


def test_a_decided_row_cannot_be_edited_or_reopened(account: tuple[TestClient, str]) -> None:
    """Skip locks the row until reopen, and a pending row is not reopened."""
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _CSV.encode())
        row = _rows(client, batch)[0]
        assert _post(client, f"/api/v1/staging/rows/{row['id']}:reopen", None) == 409
        body: dict[str, object] = {"row_ids": [row["id"]], "reason": "duplicate"}
        assert _post(client, "/api/v1/staging/rows:skip", body) == 200
        edited = client.patch(
            f"/api/v1/staging/rows/{row['id']}",
            json={"allocations": allocations_of(row)},
            headers=csrf(client),
        )
        assert edited.status_code == 409
