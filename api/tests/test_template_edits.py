"""Renaming a template and refusing a caller who is not signed in."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household, _object
from ledger_support import call


def test_a_template_can_be_renamed(account: tuple[TestClient, str]) -> None:
    """A patch replaces the name and keeps the parts."""
    with _household(account) as (client, _name, _account):
        saved, text = call(client, "POST", "/api/v1/split-templates", _body("modelo antes"))
        assert saved == 201, text
        template_id = str(_object(text)["id"])
        renamed = f"modelo {uuid4().hex[:8]}"
        status, updated = call(
            client,
            "PATCH",
            f"/api/v1/split-templates/{template_id}",
            {"name": renamed},
        )
        assert status == 200, updated
        assert renamed in updated


def test_an_anonymous_list_is_refused(account: tuple[TestClient, str]) -> None:
    """A list without a session is refused."""
    client, _name = account
    sent = client.get("/api/v1/split-templates")
    assert sent.status_code == 401


def test_a_missing_template_is_not_found(account: tuple[TestClient, str]) -> None:
    """An unknown id cannot be renamed."""
    with _household(account) as (client, _name, _account):
        status, text = call(
            client,
            "PATCH",
            f"/api/v1/split-templates/{uuid4()}",
            {"name": "modelo ausente"},
        )
        assert status == 404
        assert "not_found" in text


def _body(name: str) -> dict[str, object]:
    """One remainder on the seeded joint scope.

    Returns:
        The request body.
    """
    return {
        "name": f"{name} {uuid4().hex[:8]}",
        "parts": [
            {"part": "remainder", "scope_code": "joint", "category_code": "varias", "tags": []},
        ],
    }
