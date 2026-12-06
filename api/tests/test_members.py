"""Household members over HTTP."""

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def test_members_require_a_session(account: tuple[TestClient, str]) -> None:
    """A member list is not public."""
    client, _username = account
    response = client.get("/api/v1/members")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"


def test_create_and_edit_a_member(account: tuple[TestClient, str]) -> None:
    """A signed-in user can add a member and retire them."""
    client, username = account
    sign_in(client, username)
    created = client.post(
        "/api/v1/members",
        headers=csrf(client),
        json={"display_name": "Ada", "kind": "adult", "is_settlement_party": True},
    )
    assert created.status_code == 201
    member_id = created.json()["id"]
    edited = client.patch(
        f"/api/v1/members/{member_id}",
        headers=csrf(client),
        json={"active": False},
    )
    assert edited.status_code == 200
    assert edited.json()["active"] is False


def test_member_list_rejects_a_bad_cursor(account: tuple[TestClient, str]) -> None:
    """A cursor is a member id."""
    client, username = account
    sign_in(client, username)
    response = client.get("/api/v1/members", params={"cursor": "nope"})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_cursor"
