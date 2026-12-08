"""Trying a draft shows what it would do. The draft is not saved."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _CSV, _household
from ledger_support import call, code_of, register
from rule_lifecycle_support import _rule, _saved
from staging_flow import _pending, _stage


def test_a_synthetic_line_is_traced(account: tuple[TestClient, str]) -> None:
    """An ad hoc line returns a leaf trace and is not registered."""
    with _household(account) as (client, _name, account_id):
        body = _draft(account_id)
        status, text = call(client, "POST", "/api/v1/rules:test", body)
        assert status == 200, text
        assert '"matched":true' in text or '"matched": true' in text
        listed, page = call(client, "GET", "/api/v1/transactions")
        assert listed == 200, page
        assert '"items":[]' in page or '"items": []' in page


def test_a_saved_line_can_be_shadowed(account: tuple[TestClient, str]) -> None:
    """A later draft is shadowed, and an earlier one would take the line."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        _saved(client)
        later = _period(account_id, 1_000_000)
        status, text = call(client, "POST", "/api/v1/rules:test", later)
        assert status == 200, text
        assert '"shadowed_by": null' not in text
        assert txn_id in text
        earlier = _period(account_id, 1)
        won, body = call(client, "POST", "/api/v1/rules:test", earlier)
        assert won == 200, body
        assert '"would_shadow":true' in body or '"would_shadow": true' in body


def test_a_credit_line_is_traced(account: tuple[TestClient, str]) -> None:
    """A positive synthetic line is a credit and does not match a purchase rule."""
    with _household(account) as (client, _name, account_id):
        body = _draft(account_id)
        ad_hoc = body["ad_hoc"]
        assert isinstance(ad_hoc, dict)
        ad_hoc["sign"] = "credit"
        ad_hoc["description"] = "PAGAMENTO TESTE"
        status, text = call(client, "POST", "/api/v1/rules:test", body)
        assert status == 200, text
        assert '"matched": false' in text or '"matched":false' in text


def test_a_staged_row_prefills_a_draft(account: tuple[TestClient, str]) -> None:
    """from-transaction accepts an inbox row and does not save a rule."""
    with _household(account) as (client, _name, account_id):
        batch = _stage(client, account_id, _CSV.encode())
        row = _pending(client, batch)
        status, text = call(client, "POST", f"/api/v1/rules/from-transaction/{row['id']}", {})
        assert status == 200, text
        assert '"saved": false' in text or '"saved":false' in text
        listed, page = call(client, "GET", "/api/v1/rules")
        assert listed == 200, page
        assert '"items": []' in page or '"items":[]' in page


def test_a_line_prefills_a_draft(account: tuple[TestClient, str]) -> None:
    """from-transaction returns a match and does not save the rule."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = call(client, "POST", f"/api/v1/rules/from-transaction/{txn_id}", {})
        assert status == 200, text
        assert '"saved":false' in text or '"saved": false' in text
        assert "merchant" in text
        missing, refused = call(client, "POST", f"/api/v1/rules/from-transaction/{uuid4()}", {})
        assert missing == 404, refused
        assert code_of(refused) == "not_found"


def _draft(account_id: str) -> dict[str, object]:
    """A draft plus one synthetic purchase.

    Returns:
        The test body.
    """
    saved = _rule("modelo")
    return {
        "match": saved["match"],
        "action": saved["action"],
        "ad_hoc": {
            "description": "COMPRA LOJA TESTE",
            "amount_minor": 1050,
            "sign": "debit",
            "account_id": account_id,
        },
    }


def _period(account_id: str, priority: int) -> dict[str, object]:
    """A draft scored over the whole ledger.

    Returns:
        The test body.
    """
    saved = _rule("modelo")
    return {
        "match": saved["match"],
        "action": saved["action"],
        "period": "all",
        "priority": priority,
        "account_ids": [account_id],
    }
