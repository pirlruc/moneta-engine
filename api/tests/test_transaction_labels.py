"""Tags and bulk label refusals."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import bulk, code_of, joint_attestation, make_tag, part, put_parts, register


def test_a_tag_is_stored_on_the_part(account: tuple[TestClient, str]) -> None:
    """A known tag is stored when the parts are replaced."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        name, tag_id = make_tag(client)
        status, text = put_parts(
            client,
            txn_id,
            [{**part(-1050), "tags": [name]}],
            joint_attestation(client, -1050),
        )
        assert status == 200
        assert tag_id in text


def test_bulk_without_a_label_is_refused(account: tuple[TestClient, str]) -> None:
    """A bulk edit must name a label."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(client, {"ids": [txn_id]})
        assert status == 422
        assert code_of(text) == "invalid_body"


def test_an_unknown_scope_on_bulk_is_refused(account: tuple[TestClient, str]) -> None:
    """An unknown scope code is refused."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(client, {"ids": [txn_id], "scope_code": "nosuch"})
        assert status == 422
        assert code_of(text) == "scope_required"


def test_bulk_can_set_the_scope(account: tuple[TestClient, str]) -> None:
    """A known scope is written onto every part."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = bulk(
            client,
            {
                "ids": [txn_id],
                "scope_code": "joint",
                "attestation": joint_attestation(client, -1050),
            },
        )
        assert status == 200
        assert code_of(text) == ""
