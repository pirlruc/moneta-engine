"""Registered lines can be listed and their notes can change."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of, count_of, register


def test_a_confirmed_line_is_listed(account: tuple[TestClient, str]) -> None:
    """The list returns the line that confirm registered."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = call(
            client,
            "GET",
            "/api/v1/transactions",
            params={"account_ids": account_id, "q": "LOJA"},
        )
        assert status == 200
        assert txn_id in text
        assert count_of(text) == 1


def test_the_detail_keeps_the_confirmed_amount(account: tuple[TestClient, str]) -> None:
    """Detail shows the amount and omits the fingerprint."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        assert status == 200
        assert '"amount_minor":-1050' in text.replace(" ", "")
        assert "fingerprint" not in text


def test_notes_can_be_replaced(account: tuple[TestClient, str]) -> None:
    """A note edit leaves the source description in place."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = call(
            client,
            "PATCH",
            f"/api/v1/transactions/{txn_id}",
            {"notes": "synthetic note"},
        )
        assert status == 200
        assert "synthetic note" in text
        assert "COMPRA LOJA TESTE" in text


def test_a_note_body_cannot_carry_a_source_field(account: tuple[TestClient, str]) -> None:
    """Source fields are not on the note body."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = call(
            client,
            "PATCH",
            f"/api/v1/transactions/{txn_id}",
            {"notes": "synthetic note", "description": "COMPRA LOJA NOVA"},
        )
        assert status == 422
        assert code_of(text) == "invalid_body"
