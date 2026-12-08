"""Read and confirm helpers. They share the import fixtures."""

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _object


def inbox(client: TestClient) -> list[dict[str, object]]:
    """Return the current inbox page.

    Returns:
        The row documents.
    """
    sent = client.get("/api/v1/staging/rows?limit=50", headers=csrf(client))
    body = _object(str(sent.text))
    raw = body.get("items")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def proposal_of(row: dict[str, object]) -> dict[str, object]:
    """Return the proposal object on a row.

    Returns:
        The proposal, or an empty object.
    """
    raw = row.get("proposal")
    if not isinstance(raw, dict):
        return {}
    return {str(key): raw[key] for key in raw}


def allocations_of(row: dict[str, object]) -> list[object]:
    """Return the allocations the person would confirm.

    Returns:
        The allocation documents.
    """
    raw = proposal_of(row).get("allocations")
    if not isinstance(raw, list):
        return []
    return list(raw)


def scope_id(client: TestClient, code: str) -> str:
    """Resolve a scope code to its id.

    Returns:
        The id, or an empty string.
    """
    sent = client.get("/api/v1/scopes?limit=200", headers=csrf(client))
    body = _object(str(sent.text))
    items = body.get("items")
    if not isinstance(items, list):
        return ""
    for item in items:
        if isinstance(item, dict) and item.get("code") == code:
            return str(item["id"])
    return ""


def line_amount(row: dict[str, object]) -> int:
    """Return the staged amount.

    Returns:
        The minor units, or zero.
    """
    parsed = row.get("parsed")
    if not isinstance(parsed, dict):
        return 0
    amount = parsed.get("amount_minor")
    if isinstance(amount, bool) or not isinstance(amount, int):
        return 0
    return amount
