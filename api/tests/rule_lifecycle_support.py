"""Helpers for the rule lifecycle tests. Synthetic rows only."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf
from ledger_support import call


def _group(client: TestClient) -> str:
    """Save a group and switch it off.

    Returns:
        The group id.
    """
    status, text = call(
        client,
        "POST",
        "/api/v1/rule-groups",
        {"name": f"grupo {_token()}", "description": None, "sort": 1, "enabled": True},
    )
    assert status == 201, text
    group_id = _field(text, "id")
    patched, body = call(
        client,
        "PATCH",
        f"/api/v1/rule-groups/{group_id}",
        {"name": f"grupo {_token()}", "description": "pasta", "sort": 2, "enabled": False},
    )
    assert patched == 200, body
    return group_id


def _archive(client: TestClient, rule_id: str) -> None:
    """Archive a rule so later reorder tests see an empty active set."""
    status, text = call(client, "POST", f"/api/v1/rules/{rule_id}:archive")
    assert status == 200, text


def _saved(client: TestClient) -> tuple[str, str]:
    """Save one classify rule.

    Returns:
        The id and the response text.
    """
    status, text = call(client, "POST", "/api/v1/rules", _rule(f"regra {_token()}"))
    assert status == 201, text
    return _field(text, "id"), text


def _priority(client: TestClient, rule_id: str, expected: int) -> None:
    """Assert the stored priority."""
    status, text = call(client, "GET", f"/api/v1/rules/{rule_id}")
    assert status == 200, text
    assert f'"priority":{expected}' in text


def _patch(
    client: TestClient,
    rule_id: str,
    version: str,
    body: dict[str, object],
    *,
    header: bool = True,
) -> tuple[int, str]:
    """Send a patch, optionally with If-Match.

    Returns:
        The status and the body.
    """
    headers = csrf(client)
    if header:
        headers["If-Match"] = f'"{version}"'
    sent = client.patch(f"/api/v1/rules/{rule_id}", json=body, headers=headers)
    return int(sent.status_code), str(sent.text)


def _category(client: TestClient) -> tuple[str, str]:
    """Create an expense category.

    Returns:
        The code and the id.
    """
    code = f"c{_token()}"
    status, text = call(
        client,
        "POST",
        "/api/v1/categories",
        {
            "code": code,
            "label": {"pt-PT": "Teste", "en": "Test"},
            "kind": "expense",
            "budget_class": "discretionary",
            "sort": 1,
        },
    )
    assert status == 201, text
    return code, _field(text, "id")


def _sub(client: TestClient, category_id: str, code: str) -> tuple[str, str]:
    """Create a subcategory.

    Returns:
        The code and the id.
    """
    status, text = call(
        client,
        "POST",
        f"/api/v1/categories/{category_id}/subcategories",
        {"code": code, "label": {"pt-PT": "Teste", "en": "Test"}},
    )
    assert status == 201, text
    return code, _field(text, "id")


def _off(
    client: TestClient,
    path: str,
    body: dict[str, object],
    *,
    disable: bool,
) -> tuple[int, str]:
    """Patch a row, optionally disabling the rules that name it.

    Returns:
        The status and the body.
    """
    if disable:
        path = f"{path}?disable_rules=true"
    return call(client, "PATCH", path, body)


def _active(client: TestClient, category_id: str, disable: bool) -> tuple[int, str]:
    """Set a category inactive.

    Returns:
        The status and the body.
    """
    return _off(
        client,
        f"/api/v1/categories/{category_id}",
        {"active": False, "label": {"pt-PT": "Teste", "en": "Test"}},
        disable=disable,
    )


def _rule(name: str) -> dict[str, object]:
    """A classify rule for a synthetic merchant.

    Returns:
        The request body.
    """
    return {
        "name": name,
        "description": None,
        "match": {"all": [{"field": "description", "op": "contains", "value": "LOJA TESTE"}]},
        "action": {"type": "classify", "scope_code": "joint", "category_code": "casa", "tags": []},
        "enabled": True,
    }


def _template(name: str) -> dict[str, object]:
    """A fixed part and a remainder.

    Returns:
        The template body.
    """
    fixed = {
        "part": "fixed",
        "minor": 3500,
        "scope_code": "joint",
        "category_code": "casa",
        "tags": [],
    }
    remainder = {"part": "remainder", "scope_code": "joint", "category_code": "varias", "tags": []}
    return {"name": name, "parts": [fixed, remainder]}


def _token() -> str:
    """A short synthetic suffix.

    Returns:
        Eight hex characters.
    """
    return uuid4().hex[:8]


def _field(text: str, name: str) -> str:
    """Read the first compact JSON string field.

    Returns:
        The value.

    Raises:
        AssertionError: The field is absent.
    """
    marker = f'"{name}":"'
    start = text.find(marker)
    if start < 0:
        message = name
        raise AssertionError(message)
    rest = text[start + len(marker) :]
    return rest.split('"', 1)[0]


def _number(text: str, name: str) -> int:
    """Read a compact JSON integer field.

    Returns:
        The integer.
    """
    marker = f'"{name}":'
    start = text.find(marker)
    rest = text[start + len(marker) :]
    digits = rest.split(",", 1)[0].split("}", 1)[0]
    return int(digits)
