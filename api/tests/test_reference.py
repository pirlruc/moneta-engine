"""Tags, aliases, profiles, and the legacy map."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def test_tag_and_alias(account: tuple[TestClient, str]) -> None:
    """A tag can be added and an alias can be removed."""
    client, username = account
    sign_in(client, username)
    tag = client.post(
        "/api/v1/tags",
        headers=csrf(client),
        json={"name": f"trip-{uuid4().hex[:8]}", "kind": "trip"},
    )
    assert tag.status_code == 201
    alias = client.post(
        "/api/v1/merchant-aliases",
        headers=csrf(client),
        json={"pattern": "PINGO", "canonical": "Pingo Doce", "priority": 1},
    )
    assert alias.status_code == 201
    removed = client.delete(
        f"/api/v1/merchant-aliases/{alias.json()['id']}",
        headers=csrf(client),
    )
    assert removed.status_code == 204


def test_profile_and_legacy_apply(account: tuple[TestClient, str]) -> None:
    """A profile is stored, and a mapped legacy row can be marked applied."""
    client, username = account
    sign_in(client, username)
    profile = client.post(
        "/api/v1/import-profiles",
        headers=csrf(client),
        json={"code": f"p{uuid4().hex[:8]}", "name": "Bank", "parser": "xls", "options": {}},
    )
    assert profile.status_code == 201
    listed = client.get("/api/v1/categories", params={"limit": 200})
    category_id = listed.json()["items"][0]["id"]
    sub = client.post(
        f"/api/v1/categories/{category_id}/subcategories",
        headers=csrf(client),
        json={"code": f"s{uuid4().hex[:6]}", "label": {"pt-PT": "Detalhe", "en": "Detail"}},
    )
    mapping = client.post(
        "/api/v1/legacy-label-map",
        headers=csrf(client),
        json={
            "legacy_category": "Casa",
            "legacy_label": f"label-{uuid4().hex[:8]}",
            "subcategory_id": sub.json()["id"],
        },
    )
    assert mapping.status_code == 201
    applied = client.post("/api/v1/legacy-label-map:apply", headers=csrf(client))
    assert applied.status_code == 200
    assert applied.json()["applied"] >= 1
