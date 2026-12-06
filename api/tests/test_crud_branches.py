"""Branches the happy path does not take."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def _client(account: tuple[TestClient, str]) -> TestClient:
    """Sign in and return the client."""
    client, username = account
    return sign_in(client, username)


def test_share_edges_and_a_missing_member(account: tuple[TestClient, str]) -> None:
    """Empty shares, mixed dates, and an unknown member are refused."""
    client = _client(account)
    joint = next(
        item
        for item in client.get("/api/v1/scopes", params={"limit": 200}).json()["items"]
        if item["code"] == "joint"
    )
    empty = client.put(
        f"/api/v1/scopes/{joint['id']}/shares",
        headers=csrf(client),
        json={"shares": []},
    )
    mixed = client.put(
        f"/api/v1/scopes/{joint['id']}/shares",
        headers=csrf(client),
        json={
            "shares": [
                {"member_id": str(uuid4()), "share_bp": 5000, "valid_from": "2026-01-01"},
                {"member_id": str(uuid4()), "share_bp": 5000, "valid_from": "2026-02-01"},
            ]
        },
    )
    missing = client.put(
        f"/api/v1/scopes/{joint['id']}/shares",
        headers=csrf(client),
        json={
            "shares": [
                {"member_id": str(uuid4()), "share_bp": 10000, "valid_from": "2026-03-01"},
            ]
        },
    )
    assert empty.status_code == 422
    assert mixed.status_code == 422
    assert missing.status_code == 409


def test_blank_scope_patch_and_unknown_account_scope(account: tuple[TestClient, str]) -> None:
    """An empty scope patch is a no-op, and a missing scope on an account is not found."""
    client = _client(account)
    scope_id = client.get("/api/v1/scopes", params={"limit": 1}).json()["items"][0]["id"]
    blank = client.patch(f"/api/v1/scopes/{scope_id}", headers=csrf(client), json={})
    created = client.post(
        "/api/v1/accounts",
        headers=csrf(client),
        json={"name": "Cash", "kind": "cash", "institution": "Home", "currency": "EUR"},
    )
    edited = client.patch(
        f"/api/v1/accounts/{created.json()['id']}",
        headers=csrf(client),
        json={
            "name": "Cash",
            "kind": "cash",
            "institution": "Home",
            "currency": "EUR",
            "default_scope_code": "missing",
        },
    )
    assert blank.status_code == 200
    assert edited.status_code == 404
