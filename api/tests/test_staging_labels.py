"""Refusals and inbox filters. A refusal does not register a line."""


from fastapi.testclient import TestClient

from import_support import _CSV, _EXTRA, _household, _txn_count
from staging_flow import (
    _bulk,
    _cash,
    _confirm,
    _drop,
    _hide_cash,
    _kind,
    _missing,
    _relabel,
    _rows,
    _share,
    _show_cash,
    _stage,
)


def test_bulk_confirm_refuses_a_broken_selection(account: tuple[TestClient, str]) -> None:
    """A repeated id, an unknown id, or half a group writes nothing."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _EXTRA.encode())
        rows = _rows(client, batch)
        assert _bulk(client, [rows[0], rows[0]]) == 422
        assert _bulk(client, [_missing(rows[0])]) == 409
        _share(str(rows[0]["id"]), str(rows[1]["id"]))
        assert _bulk(client, _rows(client, batch)[:1]) == 422
        assert _txn_count() == before


def test_an_unknown_label_is_not_registered(account: tuple[TestClient, str]) -> None:
    """A category, subcategory, or tag that does not exist is refused."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _CSV.encode())
        assert _relabel(client, batch, "category_code", "nosuch") == 422
        assert _relabel(client, batch, "subcategory_code", "nosuch") == 422
        assert _relabel(client, batch, "tags", ["nosuch"]) == 422
        assert _txn_count() == before


def test_a_withdrawal_needs_a_cash_account(account: tuple[TestClient, str]) -> None:
    """Without a cash account the withdrawal stays in the inbox."""
    before = _txn_count()
    with _household(account) as (client, _username, created):
        batch = _stage(client, created, _CSV.encode())
        row_id = str(_rows(client, batch)[0]["id"])
        _kind(row_id, "withdrawal")
        hidden = _hide_cash()
        try:
            assert _confirm(client, _rows(client, batch)[0]) == 422
            cash = _cash(client)
            assert _confirm(client, _rows(client, batch)[0]) == 200
            _drop(cash)
        finally:
            _show_cash(hidden)
        assert _txn_count() == before + 1
