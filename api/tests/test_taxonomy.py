"""Categories and subcategory merge over HTTP."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def test_seeded_categories_are_listed(account: tuple[TestClient, str]) -> None:
    """The seed taxonomy is visible to a signed-in user."""
    client, username = account
    sign_in(client, username)
    response = client.get("/api/v1/categories", params={"limit": 200})
    assert response.status_code == 200
    codes = {item["code"] for item in response.json()["items"]}
    assert "casa" in codes
    assert "child_1" in codes


def test_merge_moves_a_subcategory(account: tuple[TestClient, str]) -> None:
    """Merging deletes the source and keeps the target."""
    client, username = account
    sign_in(client, username)
    code = f"c{uuid4().hex[:8]}"
    created = client.post(
        "/api/v1/categories",
        headers=csrf(client),
        json={
            "code": code,
            "label": {"pt-PT": "Extra", "en": "Extra"},
            "kind": "expense",
            "budget_class": "fixed",
            "sort": 200,
        },
    )
    assert created.status_code == 201
    category_id = created.json()["id"]
    source = _sub(client, category_id, f"a{uuid4().hex[:6]}")
    target = _sub(client, category_id, f"b{uuid4().hex[:6]}")
    merged = client.post(
        f"/api/v1/subcategories/{source}:merge",
        headers=csrf(client),
        json={"into_id": target},
    )
    assert merged.status_code == 200
    assert merged.json()["id"] == target


def _sub(client: TestClient, category_id: str, code: str) -> str:
    """Create a subcategory and return its id."""
    response = client.post(
        f"/api/v1/categories/{category_id}/subcategories",
        headers=csrf(client),
        json={"code": code, "label": {"pt-PT": code, "en": code}},
    )
    assert response.status_code == 201
    return str(response.json()["id"])
