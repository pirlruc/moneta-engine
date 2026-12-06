"""More branches the happy path does not take."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def _client(account: tuple[TestClient, str]) -> TestClient:
    """Sign in and return the client."""
    client, username = account
    return sign_in(client, username)


def test_category_patch_edges(account: tuple[TestClient, str]) -> None:
    """A missing category, a bad budget, and an active-only patch."""
    client = _client(account)
    missing = client.patch(
        f"/api/v1/categories/{uuid4()}",
        headers=csrf(client),
        json={"sort": 1},
    )
    income = client.post(
        "/api/v1/categories",
        headers=csrf(client),
        json={
            "code": f"c{uuid4().hex[:8]}",
            "label": {"pt-PT": "Extra", "en": "Extra"},
            "kind": "income",
            "budget_class": "none",
            "sort": 1,
        },
    )
    illegal = client.patch(
        f"/api/v1/categories/{income.json()['id']}",
        headers=csrf(client),
        json={"budget_class": "fixed"},
    )
    legal = client.patch(
        f"/api/v1/categories/{income.json()['id']}",
        headers=csrf(client),
        json={"active": True},
    )
    assert missing.status_code == 404
    assert illegal.status_code == 422
    assert legal.status_code == 200


def test_missing_subcategory_and_tag_and_legacy(account: tuple[TestClient, str]) -> None:
    """Unknown subcategory, tag, alias, and legacy ids are not found."""
    client = _client(account)
    unknown = str(uuid4())
    sub = client.patch(
        f"/api/v1/subcategories/{unknown}",
        headers=csrf(client),
        json={"code": "alpha", "label": {"pt-PT": "A", "en": "A"}},
    )
    merge = client.post(
        f"/api/v1/subcategories/{unknown}:merge",
        headers=csrf(client),
        json={"into_id": str(uuid4())},
    )
    tag = client.patch(
        f"/api/v1/tags/{unknown}",
        headers=csrf(client),
        json={"name": "trip", "kind": "trip"},
    )
    alias = client.patch(
        f"/api/v1/merchant-aliases/{unknown}",
        headers=csrf(client),
        json={"pattern": "X", "canonical": "Y"},
    )
    legacy = client.patch(f"/api/v1/legacy-label-map/{unknown}", headers=csrf(client), json={})
    assert sub.status_code == 404
    assert merge.status_code == 404
    assert tag.status_code == 404
    assert alias.status_code == 404
    assert legacy.status_code == 404


def test_a_renamed_tag_can_conflict(account: tuple[TestClient, str]) -> None:
    """Saving a tag onto a name that already exists is a conflict."""
    client = _client(account)
    first = f"trip-{uuid4().hex[:8]}"
    second = f"trip-{uuid4().hex[:8]}"
    client.post("/api/v1/tags", headers=csrf(client), json={"name": first, "kind": "trip"})
    created = client.post(
        "/api/v1/tags",
        headers=csrf(client),
        json={"name": second, "kind": "event"},
    )
    edited = client.patch(
        f"/api/v1/tags/{created.json()['id']}",
        headers=csrf(client),
        json={"name": first, "kind": "event"},
    )
    assert edited.status_code == 409


def test_legacy_patch_can_omit_either_field(account: tuple[TestClient, str]) -> None:
    """A legacy patch may set tags without a subcategory, and the reverse."""
    client = _client(account)
    label = f"label-{uuid4().hex[:8]}"
    created = client.post(
        "/api/v1/legacy-label-map",
        headers=csrf(client),
        json={"legacy_category": "Casa", "legacy_label": label},
    )
    tags = client.patch(
        f"/api/v1/legacy-label-map/{created.json()['id']}",
        headers=csrf(client),
        json={"tag_ids": []},
    )
    sub = client.patch(
        f"/api/v1/legacy-label-map/{created.json()['id']}",
        headers=csrf(client),
        json={"subcategory_id": None},
    )
    assert tags.status_code == 200
    assert sub.status_code == 200
