"""Edges of the rule list, the patch, and the taxonomy references."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _group,
    _rule,
    _saved,
    _token,
)


def test_more_rule_edges(account: tuple[TestClient, str]) -> None:
    """Cover archive twice, a live restore, a bad action, and the group list."""
    with _household(account) as (client, _name, _account):
        rule_id, _text = _saved(client)
        _twice(client, rule_id)
        _bad_action(client)
        _groups(client)


def _twice(client: TestClient, rule_id: str) -> None:
    """Archiving twice is a conflict, and restoring a live rule is too."""
    other, _text = _saved(client)
    live, text = call(client, "POST", f"/api/v1/rules/{other}:restore")
    assert live == 409
    assert code_of(text) == "conflict"
    _archive(client, other)
    again, body = call(client, "POST", f"/api/v1/rules/{other}:archive")
    assert again == 409
    assert code_of(body) == "conflict"
    _bulk_gaps(client, rule_id)
    _archive(client, rule_id)


def _bulk_gaps(client: TestClient, rule_id: str) -> None:
    """A missing id and a move without a group are refused."""
    missing, refused = call(
        client,
        "POST",
        "/api/v1/rules:bulk",
        {"ids": [str(uuid4())], "op": "enable"},
    )
    assert missing == 404
    assert code_of(refused) == "not_found"
    moved, denied = call(client, "POST", "/api/v1/rules:bulk", {"ids": [rule_id], "op": "move"})
    assert moved == 422
    assert code_of(denied) == "rule_reference_invalid"


def _bad_action(client: TestClient) -> None:
    """An unknown action type is refused."""
    body = _rule(f"regra {_token()}")
    body["action"] = {"type": "nope"}
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 422
    assert code_of(text) == "rule_invalid"


def _groups(client: TestClient) -> None:
    """List groups, including the page after the first id."""
    group_id = _group(client)
    listed, page = call(client, "GET", "/api/v1/rule-groups", params={"limit": "1"})
    assert listed == 200, page
    followed, body = call(client, "GET", "/api/v1/rule-groups", params={"cursor": group_id})
    assert followed == 200, body
    name = f"grupo {_token()}"
    status, text = call(
        client,
        "POST",
        "/api/v1/rule-groups",
        {"name": name, "description": None, "sort": 0, "enabled": True},
    )
    assert status == 201, text
    again, conflict = call(
        client,
        "POST",
        "/api/v1/rule-groups",
        {"name": name, "description": None, "sort": 0, "enabled": True},
    )
    assert again == 409
    assert code_of(conflict) == "conflict"
