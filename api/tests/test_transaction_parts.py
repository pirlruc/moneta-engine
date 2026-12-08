"""Replacing the parts of a registered line."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import code_of, joint_attestation, part, put_parts, register


def test_a_bad_sum_is_refused(account: tuple[TestClient, str]) -> None:
    """Parts that do not add up to the line are refused."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = put_parts(client, txn_id, [part(-1)])
        assert status == 422
        assert code_of(text) == "allocation_sum_mismatch"


def test_parts_can_be_replaced(account: tuple[TestClient, str]) -> None:
    """A replacement that sums to the line is stored."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = put_parts(
            client, txn_id, [part(-500), part(-550)], joint_attestation(client, -1050)
        )
        assert status == 200
        assert text.count('"position"') == 2


def test_an_unknown_scope_is_refused(account: tuple[TestClient, str]) -> None:
    """An unknown scope code does not change the parts."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = put_parts(client, txn_id, [{**part(-1050), "scope_code": "nosuch"}])
        assert status == 422
        assert code_of(text) == "scope_required"
