"""Edges of the rule list, the patch, and the taxonomy references."""

from uuid import uuid4

from fastapi.testclient import TestClient

from ledger_support import call, code_of
from rule_lifecycle_support import (
    _category,
    _group,
    _rule,
    _sub,
    _token,
)


def _list_edges(client: TestClient, rule_id: str) -> None:
    """Cursor, group, and lint filters, plus one bulk enable."""
    group_id = _group(client)
    listed, page = call(
        client,
        "GET",
        "/api/v1/rules",
        params={"group_id": group_id, "lint_code": "none", "cursor": rule_id},
    )
    assert listed == 200, page
    bad, text = call(client, "GET", "/api/v1/rules", params={"group_id": "nope", "limit": "no"})
    assert bad == 422
    assert code_of(text) == "invalid_body"
    enabled, body = call(client, "POST", "/api/v1/rules:bulk", {"ids": [rule_id], "op": "enable"})
    assert enabled == 200, body
    empty, group = call(client, "PATCH", f"/api/v1/rule-groups/{group_id}", {})
    assert empty == 200, group


def _classify_edges(client: TestClient) -> None:
    """A missing subcategory and a missing beneficiary are refused."""
    code, category_id = _category(client)
    sub_code, _sub_id = _sub(client, category_id, f"s{_token()}")
    missing_sub = _rule(f"regra {_token()}")
    missing_sub["action"] = {
        "type": "classify",
        "category_code": code,
        "subcategory_code": "nosuch",
        "tags": [],
    }
    status, text = call(client, "POST", "/api/v1/rules", missing_sub)
    assert status == 422
    assert code_of(text) == "rule_reference_invalid"
    named = _rule(f"regra {_token()}")
    named["action"] = {
        "type": "classify",
        "category_code": code,
        "subcategory_code": sub_code,
        "beneficiary_id": str(uuid4()),
        "tags": [],
    }
    refused, body = call(client, "POST", "/api/v1/rules", named)
    assert refused == 422
    assert code_of(body) == "rule_reference_invalid"
