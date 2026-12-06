"""Pages and edits that the happy-path tests do not reach."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def _client(account: tuple[TestClient, str]) -> TestClient:
    """Sign in and return the client."""
    client, username = account
    return sign_in(client, username)


def test_member_pages_and_a_full_edit(account: tuple[TestClient, str]) -> None:
    """A member list is paged, and a patch can change every field."""
    client = _client(account)
    first = client.post(
        "/api/v1/members",
        headers=csrf(client),
        json={"display_name": "Ada", "kind": "adult"},
    )
    client.post(
        "/api/v1/members",
        headers=csrf(client),
        json={"display_name": "Bea", "kind": "adult"},
    )
    page = client.get("/api/v1/members", params={"limit": 1})
    assert page.status_code == 200
    assert page.json()["next_cursor"]
    follow = client.get("/api/v1/members", params={"cursor": page.json()["next_cursor"]})
    assert follow.status_code == 200
    edited = client.patch(
        f"/api/v1/members/{first.json()['id']}",
        headers=csrf(client),
        json={"display_name": "Lia", "kind": "child", "is_settlement_party": False},
    )
    assert edited.status_code == 200
    assert edited.json()["kind"] == "child"


def test_scope_label_without_english(account: tuple[TestClient, str]) -> None:
    """English is optional on a scope label."""
    client = _client(account)
    member = client.post(
        "/api/v1/members",
        headers=csrf(client),
        json={"display_name": "Nia", "kind": "adult"},
    )
    created = client.post(
        "/api/v1/scopes",
        headers=csrf(client),
        json={
            "code": f"q{uuid4().hex[:8]}",
            "label": {"pt-PT": "Só"},
            "kind": "personal",
            "member_id": member.json()["id"],
        },
    )
    assert created.status_code == 201
    scope_id = created.json()["id"]
    edited = client.patch(
        f"/api/v1/scopes/{scope_id}",
        headers=csrf(client),
        json={"label": {"pt-PT": "Nova", "en": "New"}},
    )
    assert edited.status_code == 200
    assert edited.json()["label"]["en"] == "New"
    page = client.get("/api/v1/scopes", params={"limit": 1})
    follow = client.get("/api/v1/scopes", params={"cursor": page.json()["next_cursor"]})
    assert follow.status_code == 200


def test_account_list_and_edit(account: tuple[TestClient, str]) -> None:
    """An account can be listed and renamed, including one with no scope."""
    client = _client(account)
    created = client.post(
        "/api/v1/accounts",
        headers=csrf(client),
        json={"name": "Cash", "kind": "cash", "institution": "Home", "currency": "EUR"},
    )
    assert created.status_code == 201
    edited = client.patch(
        f"/api/v1/accounts/{created.json()['id']}",
        headers=csrf(client),
        json={
            "name": "Wallet",
            "kind": "cash",
            "institution": "Home",
            "currency": "EUR",
            "default_scope_code": "joint",
        },
    )
    client.post(
        "/api/v1/accounts",
        headers=csrf(client),
        json={"name": "Other", "kind": "cash", "institution": "Home", "currency": "EUR"},
    )
    listed = client.get("/api/v1/accounts", params={"limit": 1})
    follow = client.get(
        "/api/v1/accounts",
        params={"cursor": listed.json()["next_cursor"]},
    )
    assert edited.status_code == 200
    assert listed.json()["next_cursor"]
    assert follow.status_code == 200
