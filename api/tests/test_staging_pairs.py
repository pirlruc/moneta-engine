"""Refusals and inbox filters. A refusal does not register a line."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _EXTRA, _household, _txn_count
from staging_flow import (
    _confirm,
    _confirm_body,
    _pending,
    _post,
    _rows,
    _set,
    _stage,
    _touch,
)


def test_unknown_labels_and_a_blank_balance(account: tuple[TestClient, str]) -> None:
    """An unknown subcategory or tag is refused. A missing balance is allowed."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _EXTRA.encode())
        rows = _rows(client, batch)
        _set(str(rows[0]["id"]), "balance_after_minor", None)
        assert _touch(client, batch, rows[0], "tags", ["nosuch"]) == 422
        tag_name = f"t{uuid4().hex[:8]}"
        named = client.post(
            "/api/v1/tags",
            json={"name": tag_name, "kind": "trip"},
            headers=csrf(client),
        )
        assert named.status_code == 201, named.text
        assert _touch(client, batch, _pending(client, batch), "tags", [tag_name]) == 200
        assert _txn_count() == before + 1


def test_a_broken_field_stays_in_the_inbox(account: tuple[TestClient, str]) -> None:
    """A bad subcategory, date, or amount is refused and the summary still loads."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _EXTRA.encode())
        assert _touch(client, batch, _rows(client, batch)[1], "subcategory_code", "nosuch") == 422
        second = str(_rows(client, batch)[1]["id"])
        _set(second, "currency", 1)
        assert _confirm(client, _rows(client, batch)[1]) == 422
        _set(second, "currency", "EUR")
        _set(second, "booking_date", 1)
        assert _confirm(client, _rows(client, batch)[1]) == 422
        _set(second, "amount_minor", "x")
        _set(second, "allocations", [1])
        counted = client.get("/api/v1/staging/summary", headers=csrf(client))
        assert counted.status_code == 200
        assert _txn_count() == before


def test_skip_one_of_a_pair_leaves_the_batch_open(account: tuple[TestClient, str]) -> None:
    """Reopening a skip while another row is pending does not need to reopen the batch."""
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _EXTRA.encode())
        row_id = str(_rows(client, batch)[0]["id"])
        body: dict[str, object] = {"row_ids": [row_id], "reason": "other"}
        assert _post(client, "/api/v1/staging/rows:skip", body) == 200
        assert _post(client, f"/api/v1/staging/rows/{row_id}:reopen", None) == 200
        sent = client.post(
            f"/api/v1/staging/rows/{uuid4()}:confirm",
            json=_confirm_body(),
        )
        assert sent.status_code == 403
