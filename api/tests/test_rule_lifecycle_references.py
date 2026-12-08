"""Edges of the rule list, the patch, and the taxonomy references."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of, make_tag
from rule_lifecycle_support import (
    _archive,
    _field,
    _number,
    _rule,
    _saved,
    _token,
)


def test_unknown_references_are_refused(account: tuple[TestClient, str]) -> None:
    """A missing group, a taken priority, a bad scope, and a bad tag are refused."""
    with _household(account) as (client, _name, _account):
        rule_id, text = _saved(client)
        _unknown_group(client)
        _taken_priority(client, _number(text, "priority"))
        _bad_scope(client)
        tag, _tag_id = make_tag(client)
        _bad_tag(client, tag)
        _archive(client, rule_id)


def _unknown_group(client: TestClient) -> None:
    """A group id that does not exist is refused."""
    body = _rule(f"regra {_token()}")
    body["group_id"] = str(uuid4())
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 422
    assert code_of(text) == "rule_reference_invalid"


def _taken_priority(client: TestClient, priority: int) -> None:
    """Two active rules cannot share a priority."""
    body = _rule(f"regra {_token()}")
    body["priority"] = priority
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 409
    assert code_of(text) == "conflict"


def _bad_scope(client: TestClient) -> None:
    """An unknown scope is refused."""
    body = _rule(f"regra {_token()}")
    body["action"] = {
        "type": "classify",
        "scope_code": "nosuch",
        "category_code": "casa",
        "tags": [],
    }
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 422
    assert code_of(text) == "rule_reference_invalid"


def _bad_tag(client: TestClient, tag: str) -> None:
    """A tag action needs tags that exist, and a missing one is refused."""
    good = _rule(f"regra {_token()}")
    good["action"] = {"type": "tag", "tags": [tag]}
    saved, text = call(client, "POST", "/api/v1/rules", good)
    assert saved == 201, text
    _archive(client, _field(text, "id"))
    bad = _rule(f"regra {_token()}")
    bad["action"] = {"type": "tag", "tags": ["nosuch"]}
    status, refused = call(client, "POST", "/api/v1/rules", bad)
    assert status == 422
    assert code_of(refused) == "rule_reference_invalid"
