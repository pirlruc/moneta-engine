"""Edges of the rule list, the patch, and the taxonomy references."""

from uuid import uuid4

from fastapi.testclient import TestClient

from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _category,
    _field,
    _off,
    _rule,
    _sub,
    _token,
)


def _subcategory_hold(client: TestClient) -> None:
    """Deactivating a subcategory an active rule names is refused, then allowed."""
    code, category_id = _category(client)
    sub_code, sub_id = _sub(client, category_id, f"t{_token()}")
    kept, label = call(
        client,
        "PATCH",
        f"/api/v1/categories/{category_id}",
        {"label": {"pt-PT": "Teste", "en": "Test"}},
    )
    assert kept == 200, label
    rule_id = _on_subcategory(client, code, sub_code)
    held, text = _sub_active(client, sub_id, sub_code, disable=False)
    assert held == 409
    assert code_of(text) == "referenced_by_rules"
    released, body = _sub_active(client, sub_id, sub_code, disable=True)
    assert released == 200, body
    _archive(client, rule_id)


def _on_subcategory(client: TestClient, code: str, sub_code: str) -> str:
    """Save a rule that names one subcategory.

    Returns:
        The rule id.
    """
    body = _rule(f"regra {_token()}")
    body["action"] = {
        "type": "classify",
        "category_code": code,
        "subcategory_code": sub_code,
        "tags": [],
    }
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 201, text
    return _field(text, "id")


def _sub_active(client: TestClient, sub_id: str, code: str, *, disable: bool) -> tuple[int, str]:
    """Set a subcategory inactive.

    Returns:
        The status and the body.
    """
    return _off(
        client,
        f"/api/v1/subcategories/{sub_id}",
        {"code": code, "label": {"pt-PT": "Teste", "en": "Test"}, "active": False},
        disable=disable,
    )


def _beneficiary(client: TestClient) -> None:
    """A classify action may name a household member."""
    made, member = call(
        client,
        "POST",
        "/api/v1/members",
        {"display_name": "Pessoa teste", "kind": "adult"},
    )
    assert made == 201, member
    body = _rule(f"regra {_token()}")
    action = body["action"]
    assert isinstance(action, dict)
    action["beneficiary_id"] = _field(member, "id")
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 201, text
    _archive(client, _field(text, "id"))


def _history(client: TestClient, rule_id: str) -> None:
    """A missing rule and a missing revision are refused. A bare limit is too."""
    missing = str(uuid4())
    status, text = call(client, "GET", f"/api/v1/rules/{missing}/revisions")
    assert status == 404
    assert code_of(text) == "not_found"
    restored, body = call(
        client,
        "POST",
        f"/api/v1/rules/{missing}:restore-revision",
        {"version": 1},
    )
    assert restored == 404
    assert code_of(body) == "not_found"
    unknown, refused = call(
        client,
        "POST",
        f"/api/v1/rules/{rule_id}:restore-revision",
        {"version": 99},
    )
    assert unknown == 404
    assert code_of(refused) == "not_found"
    _bad_limit(client)


def _bad_limit(client: TestClient) -> None:
    """A limit that is not a number is refused."""
    limited, page = call(client, "GET", "/api/v1/rules", params={"limit": "no"})
    assert limited == 422
    assert code_of(page) == "invalid_body"


def _copies(client: TestClient, rule_id: str) -> None:
    """Twenty copies use up the generated names."""
    for _count in range(21):
        status, text = call(client, "POST", f"/api/v1/rules/{rule_id}:duplicate")
        if status != 201:
            assert status == 409
            assert code_of(text) == "conflict"
            return
        _archive(client, _field(text, "id"))
    raise AssertionError(text)
