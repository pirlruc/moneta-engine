"""Every household route refuses a caller who is not signed in."""

from uuid import uuid4

from fastapi.testclient import TestClient


def test_lists_require_a_session(account: tuple[TestClient, str]) -> None:
    """List routes are not public."""
    client, _username = account
    paths = (
        "/api/v1/members",
        "/api/v1/scopes",
        "/api/v1/accounts",
        "/api/v1/categories",
        "/api/v1/tags",
        "/api/v1/merchant-aliases",
        "/api/v1/import-profiles",
        "/api/v1/legacy-label-map",
    )
    statuses = [client.get(path).status_code for path in paths]
    assert statuses == [401] * len(paths)


def test_mutations_require_a_session(account: tuple[TestClient, str]) -> None:
    """Creating or editing a row requires a session."""
    client, _username = account
    unknown = str(uuid4())
    calls = (
        client.post("/api/v1/members", json={"display_name": "Ada", "kind": "adult"}),
        client.patch(f"/api/v1/members/{unknown}", json={"active": True}),
        client.post(
            "/api/v1/scopes",
            json={"code": "joint", "label": {"pt-PT": "Outra"}, "kind": "joint"},
        ),
        client.put(
            f"/api/v1/scopes/{unknown}/shares",
            json={"shares": []},
        ),
        client.patch(f"/api/v1/scopes/{unknown}", json={"label": {"pt-PT": "Nada"}}),
        client.post(
            "/api/v1/accounts",
            json={"name": "Cash", "kind": "cash", "institution": "Home", "currency": "EUR"},
        ),
        client.patch(
            f"/api/v1/accounts/{unknown}",
            json={"name": "Cash", "kind": "cash", "institution": "Home", "currency": "EUR"},
        ),
    )
    assert [item.status_code for item in calls] == [401] * len(calls)


def test_taxonomy_mutations_require_a_session(account: tuple[TestClient, str]) -> None:
    """Taxonomy and reference edits require a session."""
    client, _username = account
    unknown = str(uuid4())
    calls = (
        client.post(
            "/api/v1/categories",
            json={
                "code": "extra",
                "label": {"pt-PT": "Extra"},
                "kind": "income",
                "budget_class": "none",
                "sort": 1,
            },
        ),
        client.patch(f"/api/v1/categories/{unknown}", json={"active": False}),
        client.post(
            f"/api/v1/categories/{unknown}/subcategories",
            json={"code": "alpha", "label": {"pt-PT": "A"}},
        ),
        client.patch(
            f"/api/v1/subcategories/{unknown}",
            json={"code": "alpha", "label": {"pt-PT": "A"}},
        ),
        client.post(f"/api/v1/subcategories/{unknown}:merge", json={"into_id": unknown}),
        client.post("/api/v1/tags", json={"name": "trip", "kind": "trip"}),
        client.patch(f"/api/v1/tags/{unknown}", json={"name": "trip", "kind": "trip"}),
    )
    assert [item.status_code for item in calls] == [401] * len(calls)


def test_reference_mutations_require_a_session(account: tuple[TestClient, str]) -> None:
    """Aliases, profiles, and the legacy map require a session."""
    client, _username = account
    unknown = str(uuid4())
    calls = (
        client.post(
            "/api/v1/merchant-aliases",
            json={"pattern": "WORTEN", "canonical": "Worten"},
        ),
        client.patch(
            f"/api/v1/merchant-aliases/{unknown}",
            json={"pattern": "WORTEN", "canonical": "Worten"},
        ),
        client.delete(f"/api/v1/merchant-aliases/{unknown}"),
        client.post(
            "/api/v1/import-profiles",
            json={"code": "bank", "name": "Bank", "parser": "xls"},
        ),
        client.post(
            "/api/v1/legacy-label-map",
            json={"legacy_category": "Casa", "legacy_label": "Renda"},
        ),
        client.patch(f"/api/v1/legacy-label-map/{unknown}", json={"tag_ids": []}),
        client.post("/api/v1/legacy-label-map:apply"),
    )
    assert [item.status_code for item in calls] == [401] * len(calls)
