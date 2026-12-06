"""Tags, aliases, profiles, and legacy rows beyond the first create."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def _client(account: tuple[TestClient, str]) -> TestClient:
    """Sign in and return the client."""
    client, username = account
    return sign_in(client, username)


def test_tag_pages_and_a_duplicate_name(account: tuple[TestClient, str]) -> None:
    """A tag can be listed, renamed, and refused when the name is taken."""
    client = _client(account)
    name = f"trip-{uuid4().hex[:8]}"
    created = client.post(
        "/api/v1/tags",
        headers=csrf(client),
        json={"name": name, "kind": "trip"},
    )
    again = client.post(
        "/api/v1/tags",
        headers=csrf(client),
        json={"name": name, "kind": "event"},
    )
    edited = client.patch(
        f"/api/v1/tags/{created.json()['id']}",
        headers=csrf(client),
        json={"name": f"trip-{uuid4().hex[:8]}", "kind": "event"},
    )
    client.post(
        "/api/v1/tags",
        headers=csrf(client),
        json={"name": f"trip-{uuid4().hex[:8]}", "kind": "project"},
    )
    listed = client.get("/api/v1/tags", params={"limit": 1})
    follow = client.get("/api/v1/tags", params={"cursor": listed.json()["next_cursor"]})
    assert again.status_code == 409
    assert edited.status_code == 200
    assert follow.status_code == 200


def test_alias_edit_and_a_missing_delete(account: tuple[TestClient, str]) -> None:
    """An alias can be listed and edited. An unknown alias is not found."""
    client = _client(account)
    created = client.post(
        "/api/v1/merchant-aliases",
        headers=csrf(client),
        json={"pattern": "WORTEN", "canonical": "Worten"},
    )
    edited = client.patch(
        f"/api/v1/merchant-aliases/{created.json()['id']}",
        headers=csrf(client),
        json={"pattern": "WORTEN", "canonical": "Worten SA", "is_regex": False, "priority": 2},
    )
    missing = client.delete(f"/api/v1/merchant-aliases/{uuid4()}", headers=csrf(client))
    client.post(
        "/api/v1/merchant-aliases",
        headers=csrf(client),
        json={"pattern": "LIDL", "canonical": "Lidl"},
    )
    listed = client.get("/api/v1/merchant-aliases", params={"limit": 1})
    follow = client.get(
        "/api/v1/merchant-aliases",
        params={"cursor": listed.json()["next_cursor"]},
    )
    assert edited.status_code == 200
    assert missing.status_code == 404
    assert follow.status_code == 200


def test_profile_list_and_duplicate_code(account: tuple[TestClient, str]) -> None:
    """A profile code is unique, and the list is paged."""
    client = _client(account)
    code = f"p{uuid4().hex[:8]}"
    body = {"code": code, "name": "Bank", "parser": "xls", "options": {"sheet": "1"}}
    created = client.post("/api/v1/import-profiles", headers=csrf(client), json=body)
    again = client.post("/api/v1/import-profiles", headers=csrf(client), json=body)
    client.post(
        "/api/v1/import-profiles",
        headers=csrf(client),
        json={"code": f"p{uuid4().hex[:8]}", "name": "Other", "parser": "xls"},
    )
    listed = client.get("/api/v1/import-profiles", params={"limit": 1})
    follow = client.get(
        "/api/v1/import-profiles",
        params={"cursor": listed.json()["next_cursor"]},
    )
    assert created.status_code == 201
    assert again.status_code == 409
    assert follow.status_code == 200


def test_legacy_edit_and_a_duplicate(account: tuple[TestClient, str]) -> None:
    """A legacy mapping can be edited, and the same pair cannot be stored twice."""
    client = _client(account)
    label = f"label-{uuid4().hex[:8]}"
    body = {"legacy_category": "Casa", "legacy_label": label}
    created = client.post("/api/v1/legacy-label-map", headers=csrf(client), json=body)
    again = client.post("/api/v1/legacy-label-map", headers=csrf(client), json=body)
    edited = client.patch(
        f"/api/v1/legacy-label-map/{created.json()['id']}",
        headers=csrf(client),
        json={"subcategory_id": None, "tag_ids": []},
    )
    client.post(
        "/api/v1/legacy-label-map",
        headers=csrf(client),
        json={"legacy_category": "Casa", "legacy_label": f"label-{uuid4().hex[:8]}"},
    )
    listed = client.get("/api/v1/legacy-label-map", params={"limit": 1})
    follow = client.get(
        "/api/v1/legacy-label-map",
        params={"cursor": listed.json()["next_cursor"]},
    )
    assert again.status_code == 409
    assert edited.status_code == 200
    assert follow.status_code == 200
