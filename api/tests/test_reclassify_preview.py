"""Previews of registered lines. A preview does not change the line."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _household, _object
from ledger_support import call, code_of, part, put_parts, register
from reclassify_support import preview, rule, scope_of, window
from rule_lifecycle_support import _category, _sub


def test_an_anonymous_preview_is_refused(account: tuple[TestClient, str]) -> None:
    """Opening a preview requires a session."""
    client, _name = account
    status, _text = preview(client, window(None, str(uuid4())))
    assert status == 401


def test_a_missing_rule_is_refused(account: tuple[TestClient, str]) -> None:
    """A preview names a rule that exists."""
    with _household(account) as (client, _name, account_id):
        status, text = preview(client, window(str(uuid4()), account_id))
        assert status == 404
        assert code_of(text) == "not_found"
        missing, body = preview(client, window(None, account_id))
        assert missing == 422
        assert code_of(body) == "invalid_body"


def test_a_label_change_is_listed(account: tuple[TestClient, str]) -> None:
    """One matching line is a label change, and a scope filter hides it."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        code, category_id = _category(client)
        sub, _sub_id = _sub(client, category_id, f"s{uuid4().hex[:8]}")
        rule_id = rule(client, code, scope_of(txn_id), sub)
        status, text = preview(client, window(rule_id, account_id))
        assert status == 201, text
        assert '"would_change":1' in text.replace(" ", "")
        run_id = str(_object(text)["id"])
        page = client.get(f"/api/v1/reclassify-runs/{run_id}/items", headers=_headers(client))
        assert page.status_code == 200
        assert txn_id in page.text
        scoped = client.get(
            f"/api/v1/reclassify-runs/{run_id}/items?scope_change=true",
            headers=_headers(client),
        )
        assert '"items":[]' in scoped.text.replace(" ", "")


def test_a_manual_line_is_skipped_until_asked(account: tuple[TestClient, str]) -> None:
    """A hand edit is left alone unless the preview asks for it."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        held = _hand(client, txn_id)
        code, _category_id = _category(client)
        rule_id = rule(client, code, held, None)
        status, text = preview(client, window(rule_id, account_id))
        assert status == 201, text
        assert '"skipped_manual":1' in text.replace(" ", "")
        asked = window(rule_id, account_id, manual=True)
        included, body = preview(client, asked)
        assert included == 201, body
        assert '"would_change":1' in body.replace(" ", "")


def test_a_rule_that_misses_changes_nothing(account: tuple[TestClient, str]) -> None:
    """A rule that does not match leaves the line unchanged."""
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        status, text = call_rule(client, account_id, "AUSENTE")
        assert status == 201, text
        assert '"unchanged":1' in text.replace(" ", "")
        assert '"would_change":0' in text.replace(" ", "")


def test_a_ruleset_preview_can_be_empty(account: tuple[TestClient, str]) -> None:
    """A ruleset preview outside the dates changes nothing."""
    with _household(account) as (client, _name, _account_id):
        status, text = preview(client, _empty())
        assert status == 201, text
        assert '"would_change":0' in text.replace(" ", "")
        assert '"rule_id":null' in text.replace(" ", "")


def _headers(client: TestClient) -> dict[str, str]:
    """The session headers for a read.

    Returns:
        The headers.
    """
    return csrf(client)


def _hand(client: TestClient, txn_id: str) -> str:
    """Replace a line with a hand edit on its current scope.

    Returns:
        The scope code.
    """
    current = part(-1050)
    current["scope_code"] = scope_of(txn_id)
    replaced, text = put_parts(client, txn_id, [current])
    assert replaced == 200, text
    return str(current["scope_code"])


def call_rule(client: TestClient, account_id: str, name: str) -> tuple[int, str]:
    """Preview a rule that matches a different merchant.

    Returns:
        The status and the body.
    """
    code, _category_id = _category(client)
    status, text = call(
        client,
        "POST",
        "/api/v1/rules",
        {
            "name": f"regra {uuid4().hex[:8]}",
            "description": None,
            "match": {"all": [{"field": "description", "op": "contains", "value": name}]},
            "action": {
                "type": "classify",
                "scope_code": "joint",
                "category_code": code,
                "tags": [],
            },
            "enabled": True,
        },
    )
    assert status == 201, text
    return preview(client, window(str(_object(text)["id"]), account_id))


def _empty() -> dict[str, object]:
    """A ruleset preview with no lines in range.

    Returns:
        The request body.
    """
    return {"kind": "ruleset", "filter": {"from": "2020-01-01", "to": "2020-01-02"}}
