"""Manual cash entry."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, cash_body, code_of, part
from staging_flow import _cash, _drop


def test_a_cash_line_is_registered_by_the_form(account: tuple[TestClient, str]) -> None:
    """Submitting the cash form registers the line."""
    with _household(account) as (client, _name, _account):
        cash_id = _cash(client)
        try:
            status, text = call(client, "POST", "/api/v1/transactions", cash_body(cash_id, -500))
            assert status == 201
            assert "COMPRA LOJA CASA" in text
            assert '"action":"create"' in text.replace(" ", "")
        finally:
            _drop(cash_id)


def test_a_checking_account_cannot_take_a_manual_line(account: tuple[TestClient, str]) -> None:
    """Manual entry is only for a cash account."""
    with _household(account) as (client, _name, account_id):
        status, text = call(client, "POST", "/api/v1/transactions", cash_body(account_id, -500))
        assert status == 422
        assert code_of(text) == "cash_account_required"


def test_a_currency_must_match_the_account(account: tuple[TestClient, str]) -> None:
    """A cash line uses the account currency."""
    with _household(account) as (client, _name, _account):
        cash_id = _cash(client)
        try:
            body = cash_body(cash_id, -500)
            body["currency"] = "USD"
            status, text = call(client, "POST", "/api/v1/transactions", body)
            assert status == 422
            assert code_of(text) == "invalid_body"
        finally:
            _drop(cash_id)


def test_a_mixed_sign_is_refused(account: tuple[TestClient, str]) -> None:
    """A part with the wrong sign is refused even when the sum matches."""
    with _household(account) as (client, _name, _account):
        cash_id = _cash(client)
        try:
            body = cash_body(cash_id, 500)
            body["allocations"] = [part(-200), part(700)]
            status, text = call(client, "POST", "/api/v1/transactions", body)
            assert status == 422
            assert code_of(text) == "sign"
        finally:
            _drop(cash_id)
