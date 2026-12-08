"""Edges of the rule list, the patch, and the taxonomy references."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _field,
    _group,
    _patch,
    _saved,
)


def test_filters_and_a_missing_rule(account: tuple[TestClient, str]) -> None:
    """The list accepts the documented filters, and an unknown id is absent."""
    with _household(account) as (client, _name, _account):
        rule_id, text = _saved(client)
        _filters(client, _field(text, "name"))
        missing, body = call(client, "GET", f"/api/v1/rules/{uuid4()}")
        assert missing == 404
        assert code_of(body) == "not_found"
        _archive(client, rule_id)
        archived, page = call(client, "GET", "/api/v1/rules", params={"archived": "true"})
        assert archived == 200, page
        assert rule_id in page


def _filters(client: TestClient, name: str) -> None:
    """Exercise the list filters, including a search that needs escaping."""
    listed, page = call(
        client,
        "GET",
        "/api/v1/rules",
        params={"q": "%", "enabled": "true", "origin": "manual", "archived": "false"},
    )
    assert listed == 200, page
    found, body = call(client, "GET", "/api/v1/rules", params={"q": name, "limit": "1"})
    assert found == 200, body
    assert name in body
    bad, text = call(client, "GET", "/api/v1/rules", params={"enabled": "maybe"})
    assert bad == 422
    assert code_of(text) == "invalid_body"


def test_a_patch_can_replace_the_match_and_the_priority(account: tuple[TestClient, str]) -> None:
    """A current If-Match can change the tree, the note, and the priority."""
    with _household(account) as (client, _name, _account):
        rule_id, _text = _saved(client)
        group_id = _group(client)
        edited, body = _patch(
            client,
            rule_id,
            "1",
            {
                "description": "nota",
                "group_id": group_id,
                "priority": 70,
                "match": {"all": [{"field": "merchant", "op": "equals", "value": "LOJA CASA"}]},
            },
        )
        assert edited == 200, body
        assert '"priority":70' in body
        cleared, again = _patch(client, rule_id, "2", {"clear_group": True})
        assert cleared == 200, again
        _archive(client, rule_id)
