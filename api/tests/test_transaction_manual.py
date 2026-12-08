"""Manual-entry refusals and bulk subcategory checks."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import bulk, call, cash_body, code_of, register
from staging_flow import _cash, _drop


def test_an_unknown_subcategory_on_bulk_is_refused(account: tuple[TestClient, str]) -> None:
    """A subcategory that is not in the category is refused."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(client, {"ids": [txn_id], "subcategory_code": "nosuch"})
        assert status == 422
        assert code_of(text) == "invalid_body"


def test_an_unknown_tag_on_bulk_is_refused(account: tuple[TestClient, str]) -> None:
    """An unknown tag on a bulk edit is refused."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(client, {"ids": [txn_id], "tags": ["nosuch"]})
        assert status == 422
        assert code_of(text) == "invalid_body"


def test_a_missing_account_cannot_take_a_manual_line(account: tuple[TestClient, str]) -> None:
    """Manual entry of an unknown account is refused."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "POST", "/api/v1/transactions", cash_body(str(uuid4()), -500))
        assert status == 404
        assert code_of(text) == "not_found"


def test_a_repeated_cash_line_is_a_conflict(account: tuple[TestClient, str]) -> None:
    """The same cash line cannot be entered twice."""
    with _household(account) as (client, _name, _account):
        cash_id = _cash(client)
        try:
            first, _text = call(client, "POST", "/api/v1/transactions", cash_body(cash_id, -500))
            status, text = call(client, "POST", "/api/v1/transactions", cash_body(cash_id, -500))
            assert first == 201
            assert status == 409
            assert code_of(text) == "conflict"
        finally:
            _drop(cash_id)
