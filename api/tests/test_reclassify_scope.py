"""Scope changes and linked fees. A fee follows its parent."""


from fastapi.testclient import TestClient

from import_support import _household, _object
from ledger_support import call, cash_body, code_of, register
from reclassify_support import accept, label, perform, preview, rule, scope_of, window
from rule_lifecycle_support import _category
from staging_flow import _cash, _drop
from test_transaction_attest import _scope


def test_a_scope_change_needs_its_own_acceptance(account: tuple[TestClient, str]) -> None:
    """A scope change is not applied with the label changes."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        scope_code, scope_id = _scope(client)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, scope_code)
        assert '"scope_changes":1' in opened[2].replace(" ", "")
        held, text = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert held == 200, text
        assert '"written":0' in text.replace(" ", "")
        bad = _yes(txn_id, scope_id, 1)
        refused, body = accept(client, opened[0], opened[1], bad)
        assert refused == 409
        assert code_of(body) == "attestation_mismatch"


def test_an_accepted_scope_change_is_written(account: tuple[TestClient, str]) -> None:
    """Listing the line and repeating the summary applies the new scope."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        scope_code, scope_id = _scope(client)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, scope_code)
        status, text = accept(client, opened[0], opened[1], _yes(txn_id, scope_id, -1050))
        assert status == 202, text
        perform(opened[0])
        assert label(txn_id) == code
        assert scope_of(txn_id) == scope_code


def test_a_linked_fee_follows_its_parent(account: tuple[TestClient, str]) -> None:
    """A conversion fee is skipped, then takes the parent's new labels."""
    with _household(account) as (client, _name, _account_id):
        cash_id = _cash(client)
        try:
            _fee(client, cash_id)
        finally:
            _drop(cash_id)


def _fee(client: TestClient, cash_id: str) -> None:
    """Link a fee and apply a label change to its parent."""
    parent = _line(client, cash_id, -100, "COMPRA LOJA TESTE")
    fee = _line(client, cash_id, -10, "TAXA TESTE")
    linked, text = call(
        client,
        "POST",
        f"/api/v1/transactions/{parent}/links",
        {"to_txn_id": fee, "link_type": "fx_fee"},
    )
    assert linked == 201, text
    code, _category_id = _category(client)
    rule_id = rule(client, code, "joint", None)
    status, body = preview(client, window(rule_id, cash_id, manual=True))
    assert status == 201, body
    assert '"skipped_linked":1' in body.replace(" ", "")
    opened = _object(body)
    applied, sent = accept(
        client,
        str(opened["id"]),
        str(opened["result_hash"]),
        {"accept_label_changes": True},
    )
    assert applied == 202, sent
    perform(str(opened["id"]))
    assert label(fee) == code


def _open(client: TestClient, account_id: str, code: str, scope_code: str) -> tuple[str, str, str]:
    """Preview a rule that moves the line to another scope.

    Returns:
        The run id, the hash, and the body.
    """
    rule_id = rule(client, code, scope_code, None)
    status, text = preview(client, window(rule_id, account_id))
    assert status == 201, text
    found = _object(text)
    return str(found["id"]), str(found["result_hash"]), text


def _yes(txn_id: str, scope_id: str, total: int) -> dict[str, object]:
    """Accept one scope change and repeat its summary.

    Returns:
        The apply body.
    """
    summary: dict[str, object] = {
        "by_scope": [{"scope_id": scope_id, "count": 1, "total_minor": total}],
        "total_count": 1,
        "total_minor": total,
    }
    return {
        "accept_label_changes": False,
        "accepted_scope_change_ids": [txn_id],
        "attestation": summary,
    }


def _line(client: TestClient, cash_id: str, amount: int, description: str) -> str:
    """Register one cash line.

    Returns:
        The transaction id.
    """
    body = cash_body(cash_id, amount)
    body["description"] = description
    status, text = call(client, "POST", "/api/v1/transactions", body)
    assert status == 201, text
    return str(_object(text)["id"])
