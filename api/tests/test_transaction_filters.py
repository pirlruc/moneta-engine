"""List filters for registered lines."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import bulk, call, count_of, label_of, make_tag, register


def test_filters_keep_the_registered_line(account: tuple[TestClient, str]) -> None:
    """Date, amount, type, and merchant filters can select the line."""
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        params = {
            "account_ids": account_id,
            "from": "2024-01-01",
            "to": "2024-01-31",
            "amount_min": -2000,
            "amount_max": -1,
            "kind": "purchase",
            "merchant_key": "LOJA TESTE",
            "has_split": False,
            "linked": False,
        }
        status, text = call(client, "GET", "/api/v1/transactions", params=params)
        assert status == 200
        assert count_of(text) == 1


def test_a_later_date_excludes_the_line(account: tuple[TestClient, str]) -> None:
    """A date range after the line returns an empty page."""
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        status, text = call(
            client,
            "GET",
            "/api/v1/transactions",
            params={"account_ids": account_id, "from": "2024-02-01"},
        )
        assert status == 200
        assert count_of(text) == 0


def test_a_tag_filter_matches_the_bulk_edit(account: tuple[TestClient, str]) -> None:
    """A tag set by bulk update is a list filter."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        name, tag_id = make_tag(client)
        status, _text = bulk(client, {"ids": [txn_id], "tags": [name]})
        listed, page = call(
            client,
            "GET",
            "/api/v1/transactions",
            params={"account_ids": account_id, "tag_ids": tag_id},
        )
        assert status == 200 and listed == 200
        assert count_of(page) == 1


def test_scope_and_category_filters_match(account: tuple[TestClient, str]) -> None:
    """Scope and category filters select the line."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        _status, text = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        scope = label_of(text, "scope_id")
        category = label_of(text, "category_id")
        status, page = call(
            client,
            "GET",
            "/api/v1/transactions",
            params={"account_ids": account_id, "scope_ids": scope, "category_ids": category},
        )
        assert status == 200
        assert count_of(page) == 1
