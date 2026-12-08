"""Edges of the rule list, the patch, and the taxonomy references."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _field,
    _patch,
    _rule,
    _saved,
    _token,
)
from test_rule_lifecycle_holds import _beneficiary, _copies, _history, _subcategory_hold


def test_the_remaining_rule_refusals(account: tuple[TestClient, str]) -> None:
    """Priorities, copies, groups, and taxonomy holds that the first tests left open."""
    with _household(account) as (client, _name, _account):
        rule_id, text = _saved(client)
        _free_priority(client)
        _rename_clash(client, _field(text, "name"))
        _plain_match(client, rule_id)
        _bulk_archive(client)
        _group_edges(client)
        _subcategory_hold(client)
        _beneficiary(client)
        _history(client, rule_id)
        _copies(client, rule_id)
        _archive(client, rule_id)


def _free_priority(client: TestClient) -> None:
    """An unused priority is stored as given."""
    body = _rule(f"regra {_token()}")
    body["priority"] = 800000 + int(_token(), 16) % 10000
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 201, text
    _archive(client, _field(text, "id"))


def _rename_clash(client: TestClient, name: str) -> None:
    """A patch cannot take another rule's name."""
    other, _text = _saved(client)
    status, body = _patch(client, other, "1", {"name": name})
    assert status == 409
    assert code_of(body) == "conflict"
    _archive(client, other)


def _plain_match(client: TestClient, rule_id: str) -> None:
    """If-Match may be unquoted, and a word is a stale version."""
    headers = csrf(client)
    headers["If-Match"] = "1"
    sent = client.patch(f"/api/v1/rules/{rule_id}", json={"enabled": True}, headers=headers)
    assert sent.status_code == 200, sent.text
    stale, text = _patch(client, rule_id, "soon", {"enabled": True})
    assert stale == 412
    assert code_of(text) == "rule_version_conflict"


def _bulk_archive(client: TestClient) -> None:
    """Archiving twice through the bulk route conflicts."""
    rule_id, _text = _saved(client)
    first, body = call(client, "POST", "/api/v1/rules:bulk", {"ids": [rule_id], "op": "archive"})
    assert first == 200, body
    second, text = call(client, "POST", "/api/v1/rules:bulk", {"ids": [rule_id], "op": "archive"})
    assert second == 409
    assert code_of(text) == "conflict"


def _group_edges(client: TestClient) -> None:
    """A missing group is a 404, and a repeated name is a conflict."""
    missing, text = call(client, "PATCH", f"/api/v1/rule-groups/{uuid4()}", {})
    assert missing == 404
    assert code_of(text) == "not_found"
    first, left = call(client, "POST", "/api/v1/rule-groups", {"name": f"grupo {_token()}"})
    second, right = call(client, "POST", "/api/v1/rule-groups", {"name": f"grupo {_token()}"})
    assert first == 201, left
    assert second == 201, right
    clash, body = call(
        client,
        "PATCH",
        f"/api/v1/rule-groups/{_field(right, 'id')}",
        {"name": _field(left, "name")},
    )
    assert clash == 409
    assert code_of(body) == "conflict"
