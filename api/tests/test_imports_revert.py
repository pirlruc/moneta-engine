"""Revert and refusal of an upload. A proposal does not register a line."""

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import (
    _CSV,
    _batches,
    _edited_line,
    _household,
    _object,
    _rows,
    _txn_count,
    _upload,
)
from moneta_ingest.sniff import MAX_UPLOAD_BYTES


def test_revert_refuses_a_line_edited_after_confirmation(account: tuple[TestClient, str]) -> None:
    """A later edit blocks revert until force is set."""
    with _household(account) as (client, username, created):
        batch_id = _batch(client, created)
        _edited_line(created, username, batch_id)
        _refused(client, batch_id)
        _forced(client, batch_id)


def test_an_oversized_body_is_refused_before_it_is_a_batch(account: tuple[TestClient, str]) -> None:
    """A declared body over the cap does not create a batch."""
    with _household(account) as (client, _username, created):
        blob = b"a" * (MAX_UPLOAD_BYTES + 70_000)
        status, text = _upload(client, created, blob)
        assert status == 413
        assert _object(text)["code"] == "body_too_large"
        assert _batches(created) == 0


def test_bytes_that_are_not_a_statement_are_not_staged(account: tuple[TestClient, str]) -> None:
    """Random bytes are a parse error and the ledger is untouched."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        status, text = _upload(client, created, b"\x00\x01not-a-statement")
        assert status == 422
        assert _object(text)["code"] == "unsupported_type"
        assert _txn_count() == before
        assert _batches(created) == 0


def _batch(client: TestClient, account_id: str) -> str:
    """Upload the synthetic file.

    Returns:
        The batch id.
    """
    status, text = _upload(client, account_id, _CSV.encode())
    assert status == 201, text
    return str(_object(text)["id"])


def _refused(client: TestClient, batch_id: str) -> None:
    """Revert without force is refused."""
    refused = client.post(f"/api/v1/imports/{batch_id}:revert", headers=csrf(client))
    assert int(refused.status_code) == 409
    assert str(refused.text).find("edited_after_confirm") > 0


def _forced(client: TestClient, batch_id: str) -> None:
    """Force revert discards the inbox rows."""
    forced = client.post(f"/api/v1/imports/{batch_id}:revert?force=true", headers=csrf(client))
    assert int(forced.status_code) == 200, str(forced.text)
    assert str(forced.text).find("reverted") > 0
    assert _rows(batch_id) == 0
