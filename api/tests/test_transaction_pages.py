"""Pages and anonymous detail."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household, _object
from ledger_support import call, cash_body, code_of, count_of, part, register
from staging_flow import _cash, _drop


def test_a_link_needs_two_lines(account: tuple[TestClient, str]) -> None:
    """A link to a missing line is refused."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        missing = str(uuid4())
        status, text = call(
            client,
            "POST",
            f"/api/v1/transactions/{txn_id}/links",
            {"to_txn_id": missing, "link_type": "refund"},
        )
        gone, gone_text = call(
            client,
            "POST",
            f"/api/v1/transactions/{missing}/links",
            {"to_txn_id": txn_id, "link_type": "refund"},
        )
        assert status == 404 and gone == 404
        assert code_of(text) == "not_found"
        assert code_of(gone_text) == "not_found"


def test_the_list_can_omit_the_account_filter(account: tuple[TestClient, str]) -> None:
    """A list with no account filter still returns registered lines."""
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        status, text = call(client, "GET", "/api/v1/transactions")
        assert status == 200
        assert count_of(text) >= 1


def test_the_list_pages_by_cursor(account: tuple[TestClient, str]) -> None:
    """A full page names the cursor of the next line."""
    with _household(account) as (client, _name, _account):
        cash_id = _cash(client)
        try:
            first = cash_body(cash_id, -500)
            second = cash_body(cash_id, -700)
            second["description"] = "COMPRA LOJA NOVA"
            second["booking_date"] = "2024-01-04"
            second["value_date"] = "2024-01-04"
            second["allocations"] = [part(-700)]
            assert call(client, "POST", "/api/v1/transactions", first)[0] == 201
            assert call(client, "POST", "/api/v1/transactions", second)[0] == 201
            status, text = call(
                client,
                "GET",
                "/api/v1/transactions",
                params={"account_ids": cash_id, "limit": 1},
            )
            cursor = _object(text).get("next_cursor")
            assert status == 200
            assert isinstance(cursor, str)
            followed, page = call(
                client,
                "GET",
                "/api/v1/transactions",
                params={"account_ids": cash_id, "limit": 1, "cursor": cursor},
            )
            assert followed == 200
            assert count_of(page) == 1
        finally:
            _drop(cash_id)


def test_an_anonymous_detail_is_refused(account: tuple[TestClient, str]) -> None:
    """A detail read without a session is refused."""
    client, _name = account
    sent = client.get(f"/api/v1/transactions/{uuid4()}")
    assert sent.status_code == 401
