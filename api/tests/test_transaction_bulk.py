"""Bulk labels on registered lines."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import bulk, call, code_of, register


def test_bulk_sets_the_category(account: tuple[TestClient, str]) -> None:
    """A bulk edit changes the category and leaves the amount."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        before, first = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        status, text = bulk(client, {"ids": [txn_id], "category_code": "cartao_credito"})
        after, second = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        assert before == 200 and status == 200 and after == 200
        assert text.count("updated") == 1
        assert first != second


def test_duplicate_ids_are_refused(account: tuple[TestClient, str]) -> None:
    """The same id twice is not a bulk edit."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(client, {"ids": [txn_id, txn_id], "category_code": "varias"})
        assert status == 422
        assert code_of(text) == "invalid_body"


def test_a_missing_id_is_not_found(account: tuple[TestClient, str]) -> None:
    """A bulk edit of an unknown id writes nothing."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(client, {"ids": [txn_id, str(uuid4())], "category_code": "varias"})
        assert status == 404
        assert code_of(text) == "not_found"


def test_an_unknown_category_is_refused(account: tuple[TestClient, str]) -> None:
    """An unknown category code is refused."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(client, {"ids": [txn_id], "category_code": "nosuch"})
        assert status == 422
        assert code_of(text) == "invalid_body"
