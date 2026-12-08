"""Links between registered lines."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household, _object
from ledger_support import call, cash_body, code_of, register
from staging_flow import _cash, _drop


def test_two_lines_can_be_linked_and_unlinked(account: tuple[TestClient, str]) -> None:
    """A manual link can be added and then removed."""
    with _household(account) as (client, _name, account_id):
        cash_id = _cash(client)
        try:
            left = register(client, account_id)
            status, text = call(client, "POST", "/api/v1/transactions", cash_body(cash_id, -500))
            assert status == 201
            right = str(_object(text)["id"])
            linked, link_text = call(
                client,
                "POST",
                f"/api/v1/transactions/{left}/links",
                {"to_txn_id": right, "link_type": "refund"},
            )
            assert linked == 201
            link_id = str(_object(link_text)["id"])
            removed, _body = call(client, "DELETE", f"/api/v1/transactions/{left}/links/{link_id}")
            assert removed == 204
        finally:
            _drop(cash_id)


def test_a_line_cannot_link_to_itself(account: tuple[TestClient, str]) -> None:
    """A self link is refused."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = call(
            client,
            "POST",
            f"/api/v1/transactions/{txn_id}/links",
            {"to_txn_id": txn_id, "link_type": "refund"},
        )
        assert status == 422
        assert code_of(text) == "invalid_body"


def test_a_repeated_link_type_is_a_conflict(account: tuple[TestClient, str]) -> None:
    """One line has one link of each type."""
    with _household(account) as (client, _name, account_id):
        cash_id = _cash(client)
        try:
            left = register(client, account_id)
            _status, text = call(client, "POST", "/api/v1/transactions", cash_body(cash_id, -500))
            right = str(_object(text)["id"])
            body = {"to_txn_id": right, "link_type": "refund"}
            call(client, "POST", f"/api/v1/transactions/{left}/links", body)
            status, refused = call(client, "POST", f"/api/v1/transactions/{left}/links", body)
            assert status == 409
            assert code_of(refused) == "conflict"
        finally:
            _drop(cash_id)


def test_a_missing_link_is_not_found(account: tuple[TestClient, str]) -> None:
    """Deleting an unknown link is a not-found."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = call(client, "DELETE", f"/api/v1/transactions/{txn_id}/links/{uuid4()}")
        assert status == 404
        assert code_of(text) == "not_found"
