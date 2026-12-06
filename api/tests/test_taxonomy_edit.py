"""Category edits and subcategory refusals."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def test_category_edit_and_a_subcategory_rename(account: tuple[TestClient, str]) -> None:
    """A category patch and a subcategory patch both stick."""
    client, username = account
    sign_in(client, username)
    created = client.post(
        "/api/v1/categories",
        headers=csrf(client),
        json={
            "code": f"c{uuid4().hex[:8]}",
            "label": {"pt-PT": "Extra", "en": "Extra"},
            "kind": "expense",
            "budget_class": "fixed",
            "sort": 3,
        },
    )
    edited = client.patch(
        f"/api/v1/categories/{created.json()['id']}",
        headers=csrf(client),
        json={"label": {"pt-PT": "Nova", "en": "New"}, "sort": 4, "active": False},
    )
    sub = client.post(
        f"/api/v1/categories/{created.json()['id']}/subcategories",
        headers=csrf(client),
        json={"code": f"s{uuid4().hex[:6]}", "label": {"pt-PT": "D", "en": "D"}},
    )
    renamed = client.patch(
        f"/api/v1/subcategories/{sub.json()['id']}",
        headers=csrf(client),
        json={"code": f"t{uuid4().hex[:6]}", "label": {"pt-PT": "E", "en": "E"}},
    )
    assert edited.status_code == 200
    assert edited.json()["active"] is False
    assert renamed.status_code == 200


def test_subcategory_missing_parent_and_duplicate_code(account: tuple[TestClient, str]) -> None:
    """A subcategory needs a real category and a free code."""
    client, username = account
    sign_in(client, username)
    missing = client.post(
        f"/api/v1/categories/{uuid4()}/subcategories",
        headers=csrf(client),
        json={"code": "alpha", "label": {"pt-PT": "A", "en": "A"}},
    )
    parent = client.get("/api/v1/categories", params={"limit": 1})
    follow = client.get(
        "/api/v1/categories",
        params={"cursor": parent.json()["next_cursor"]},
    )
    category_id = parent.json()["items"][0]["id"]
    body = {"code": f"s{uuid4().hex[:6]}", "label": {"pt-PT": "D", "en": "D"}}
    client.post(
        f"/api/v1/categories/{category_id}/subcategories",
        headers=csrf(client),
        json=body,
    )
    again = client.post(
        f"/api/v1/categories/{category_id}/subcategories",
        headers=csrf(client),
        json=body,
    )
    assert missing.status_code == 404
    assert again.status_code == 409
    assert follow.status_code == 200
