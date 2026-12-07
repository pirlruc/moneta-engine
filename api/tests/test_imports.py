"""An upload stays in the inbox. The ledger is unchanged until a person confirms."""

from fastapi.testclient import TestClient

from import_support import (
    _CSV,
    _EXTRA,
    _household,
    _ledger_line,
    _object,
    _same_fingerprint,
    _txn_count,
    _txn_count_for,
    _upload,
)

_CSV_BYTES = _CSV.encode()


def test_an_upload_is_staged_and_a_second_copy_is_refused(account: tuple[TestClient, str]) -> None:
    """The ledger count stays the same, and the same file returns the first batch."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        body = _staged(client, created, _CSV_BYTES)
        assert body["pending"] == 1
        assert body["skipped"] == 0
        assert _txn_count() == before
        _same_file(client, created, str(body["id"]))


def test_a_close_line_stays_pending_with_a_warning(account: tuple[TestClient, str]) -> None:
    """Same amount and text, with a balance on only one side, is not skipped."""
    with _household(account) as (client, username, created):
        _ledger_line(created, username)
        body = _staged(client, created, _CSV_BYTES)
        assert body["pending"] == 1
        assert body["possible_duplicates"] == 1
        assert _txn_count_for(created) == 0


def test_a_registered_line_is_skipped_as_a_duplicate(account: tuple[TestClient, str]) -> None:
    """The same fingerprint and rank in the ledger is skipped, not registered again."""
    with _household(account) as (client, username, created):
        _same_fingerprint(created, username)
        body = _staged(client, created, _CSV_BYTES)
        assert body["skipped"] == 1
        assert body["pending"] == 0


def test_a_pending_line_in_another_batch_is_skipped(account: tuple[TestClient, str]) -> None:
    """An open batch already holding the line makes the copy a skipped duplicate."""
    with _household(account) as (client, _username, created):
        assert _staged(client, created, _CSV_BYTES)["pending"] == 1
        body = _staged(client, created, _EXTRA.encode())
        assert body["skipped"] == 1
        assert body["pending"] == 1


def _staged(client: TestClient, account_id: str, data: bytes) -> dict[str, object]:
    """Upload a file that the inbox accepts.

    Returns:
        The batch document.
    """
    status, text = _upload(client, account_id, data)
    assert status == 201, text
    return _object(text)


def _same_file(client: TestClient, account_id: str, batch_id: str) -> None:
    """The second copy names the first batch."""
    status, text = _upload(client, account_id, _CSV_BYTES)
    assert status == 409
    body = _object(text)
    assert body["code"] == "already_imported"
    errors = body["errors"]
    assert isinstance(errors, list)
    item = errors[0]
    assert isinstance(item, dict)
    assert item["message"] == batch_id
