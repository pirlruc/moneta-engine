"""Session and cursor checks for the ledger list."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of


def test_an_anonymous_reader_is_refused(account: tuple[TestClient, str]) -> None:
    """A list without a session is refused."""
    client, _name = account
    sent = client.get("/api/v1/transactions")
    assert sent.status_code == 401


def test_an_anonymous_edit_is_refused(account: tuple[TestClient, str]) -> None:
    """A note edit without a session is refused."""
    client, _name = account
    sent = client.patch(f"/api/v1/transactions/{uuid4()}", json={"notes": "synthetic note"})
    assert sent.status_code == 401


def test_a_missing_line_is_not_found(account: tuple[TestClient, str]) -> None:
    """An unknown id is not a registered line."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "GET", f"/api/v1/transactions/{uuid4()}")
        assert status == 404
        assert code_of(text) == "not_found"


def test_a_bad_cursor_is_refused(account: tuple[TestClient, str]) -> None:
    """A cursor that is not a UUID is refused."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "GET", "/api/v1/transactions", params={"cursor": "nope"})
        assert status == 422
        assert code_of(text) == "invalid_cursor"
