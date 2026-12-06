"""Refusals for missing rows, duplicate codes, and illegal merges."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def _client(account: tuple[TestClient, str]) -> TestClient:
    """Sign in and return the client."""
    client, username = account
    return sign_in(client, username)


def test_missing_rows(account: tuple[TestClient, str]) -> None:
    """Unknown ids are not found."""
    client = _client(account)
    unknown = uuid4()
    member = client.patch(
        f"/api/v1/members/{unknown}",
        headers=csrf(client),
        json={"active": True},
    )
    scope = client.patch(
        f"/api/v1/scopes/{unknown}",
        headers=csrf(client),
        json={"label": {"pt-PT": "Nada"}},
    )
    account_row = client.patch(
        f"/api/v1/accounts/{unknown}",
        headers=csrf(client),
        json={"name": "X", "kind": "cash", "institution": "Y", "currency": "EUR"},
    )
    assert member.status_code == 404
    assert scope.status_code == 404
    assert account_row.status_code == 404


def test_unknown_scope_and_bad_cursor(account: tuple[TestClient, str]) -> None:
    """A missing scope code and a bad cursor are refused."""
    client = _client(account)
    created = client.post(
        "/api/v1/accounts",
        headers=csrf(client),
        json={
            "name": "Nope",
            "kind": "checking",
            "institution": "Bank",
            "currency": "EUR",
            "default_scope_code": "missing",
        },
    )
    shares = client.put(
        f"/api/v1/scopes/{uuid4()}/shares",
        headers=csrf(client),
        json={
            "shares": [
                {"member_id": str(uuid4()), "share_bp": 10000, "valid_from": "2026-01-01"},
            ]
        },
    )
    cursor = client.get("/api/v1/scopes", params={"cursor": "nope"})
    assert created.status_code == 404
    assert shares.status_code == 404
    assert cursor.status_code == 422


def test_duplicate_category_and_bad_budget(account: tuple[TestClient, str]) -> None:
    """A repeated category code conflicts, and an expense cannot be budget none."""
    client = _client(account)
    body = {
        "code": f"c{uuid4().hex[:8]}",
        "label": {"pt-PT": "Extra", "en": "Extra"},
        "kind": "expense",
        "budget_class": "fixed",
        "sort": 1,
    }
    created = client.post("/api/v1/categories", headers=csrf(client), json=body)
    again = client.post("/api/v1/categories", headers=csrf(client), json=body)
    patched = client.patch(
        f"/api/v1/categories/{created.json()['id']}",
        headers=csrf(client),
        json={"budget_class": "none"},
    )
    assert again.status_code == 409
    assert patched.status_code == 422


def test_merge_refuses_itself_and_another_category(account: tuple[TestClient, str]) -> None:
    """A merge stays inside one category and cannot target itself."""
    client = _client(account)
    first = _category(client)
    second = _category(client)
    source = _sub(client, first)
    other = _sub(client, second)
    itself = client.post(
        f"/api/v1/subcategories/{source}:merge",
        headers=csrf(client),
        json={"into_id": source},
    )
    across = client.post(
        f"/api/v1/subcategories/{source}:merge",
        headers=csrf(client),
        json={"into_id": other},
    )
    assert itself.status_code == 422
    assert itself.json()["code"] == "merge_self"
    assert across.json()["code"] == "same_category"


def _category(client: TestClient) -> str:
    """Create a category and return its id."""
    response = client.post(
        "/api/v1/categories",
        headers=csrf(client),
        json={
            "code": f"c{uuid4().hex[:8]}",
            "label": {"pt-PT": "Extra", "en": "Extra"},
            "kind": "income",
            "budget_class": "none",
            "sort": 2,
        },
    )
    assert response.status_code == 201
    return str(response.json()["id"])


def _sub(client: TestClient, category_id: str) -> str:
    """Create a subcategory and return its id."""
    response = client.post(
        f"/api/v1/categories/{category_id}/subcategories",
        headers=csrf(client),
        json={"code": f"s{uuid4().hex[:6]}", "label": {"pt-PT": "D", "en": "D"}},
    )
    assert response.status_code == 201
    return str(response.json()["id"])
