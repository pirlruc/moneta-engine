"""Edges of the rule list, the patch, and the taxonomy references."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _number,
    _patch,
    _rule,
    _saved,
    _token,
)
from test_rule_lifecycle_queries import _classify_edges, _list_edges


def test_refused_edits(account: tuple[TestClient, str]) -> None:
    """Missing rows, a bad patch, and the list filters that were still open."""
    with _household(account) as (client, _name, _account):
        rule_id, text = _saved(client)
        _missing(client)
        _bad_patch(client, rule_id, _number(text, "priority"))
        _list_edges(client, rule_id)
        _classify_edges(client)
        _archive(client, rule_id)


def _missing(client: TestClient) -> None:
    """An unknown id is a 404 on edit, archive, and duplicate."""
    missing = str(uuid4())
    status, text = _patch(client, missing, "1", {"enabled": False})
    assert status == 404
    assert code_of(text) == "not_found"
    archived, body = call(client, "POST", f"/api/v1/rules/{missing}:archive")
    assert archived == 404
    assert code_of(body) == "not_found"
    copied, duplicate = call(client, "POST", f"/api/v1/rules/{missing}:duplicate")
    assert copied == 404
    assert code_of(duplicate) == "not_found"


def _bad_patch(client: TestClient, rule_id: str, _priority: int) -> None:
    """A bad tree, a missing group, and a taken priority are refused."""
    edited, text = _patch(
        client,
        rule_id,
        "1",
        {"match": {"field": "description", "op": "contains", "value": "LOJA TESTE"}},
    )
    assert edited == 422
    assert code_of(text) == "rule_invalid"
    grouped, body = _patch(client, rule_id, "1", {"group_id": str(uuid4())})
    assert grouped == 422
    assert code_of(body) == "rule_reference_invalid"
    other, other_text = _saved(client)
    taken, refused = _patch(client, rule_id, "1", {"priority": _number(other_text, "priority")})
    assert taken == 409
    assert code_of(refused) == "conflict"
    _archive(client, other)
    _zero(client)


def _zero(client: TestClient) -> None:
    """Priority zero is not a place in the order."""
    zero = _rule(f"regra {_token()}")
    zero["priority"] = 0
    status, conflict = call(client, "POST", "/api/v1/rules", zero)
    assert status == 409
    assert code_of(conflict) == "conflict"
