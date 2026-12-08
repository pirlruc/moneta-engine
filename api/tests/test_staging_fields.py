"""Refusals and inbox filters. A refusal does not register a line."""


from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _CSV, _EXTRA, _household, _txn_count
from staging_flow import (
    _bulk,
    _bulk_scope,
    _confirm,
    _pending,
    _rows,
    _send,
    _set,
    _split,
    _stage,
)
from staging_support import allocations_of


def test_a_broken_document_is_not_registered(account: tuple[TestClient, str]) -> None:
    """A date that is not a day, and a proposal that is not a list, stay pending."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _CSV.encode())
        row_id = str(_rows(client, batch)[0]["id"])
        _set(row_id, "booking_date", "not-a-day")
        assert _confirm(client, _rows(client, batch)[0]) == 422
        _set(row_id, "allocations", "nope")
        counted = client.get("/api/v1/staging/summary", headers=csrf(client))
        assert counted.status_code == 200
        assert _confirm(client, _rows(client, batch)[0]) == 422
        assert _txn_count() == before


def test_a_changed_proposal_is_refused_on_confirm(account: tuple[TestClient, str]) -> None:
    """The stored proposal is what gets registered, and a bad hash is refused."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _CSV.encode())
        row = _rows(client, batch)[0]
        saved = allocations_of(row)
        _set(str(row["id"]), "allocations", "nope")
        assert _send(client, str(row["id"]), saved, str(row["proposal_hash"])) == 422
        other = _stage(client, created, _EXTRA.encode())
        pending = _pending(client, other)
        stale = dict(pending)
        stale["proposal_hash"] = "0" * 64
        assert _bulk(client, [stale]) == 409
        assert _bulk_scope(client, other) == 422
        assert _txn_count() == before


def test_one_scope_can_hold_two_parts(account: tuple[TestClient, str]) -> None:
    """A second part in the same scope does not increment the scope count."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _CSV.encode())
        assert _split(client, batch) == 200
        assert _txn_count() == before + 1
