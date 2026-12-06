"""Scopes and joint shares over HTTP."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def _member(client: TestClient, name: str) -> str:
    """Create a member and return the id."""
    response = client.post(
        "/api/v1/members",
        headers=csrf(client),
        json={"display_name": name, "kind": "adult"},
    )
    assert response.status_code == 201
    return str(response.json()["id"])


def test_personal_scope_names_a_member(account: tuple[TestClient, str]) -> None:
    """A personal scope is tied to one member."""
    client, username = account
    sign_in(client, username)
    member_id = _member(client, "Nia")
    code = f"p{uuid4().hex[:8]}"
    created = client.post(
        "/api/v1/scopes",
        headers=csrf(client),
        json={
            "code": code,
            "label": {"pt-PT": "Pessoal", "en": "Personal"},
            "kind": "personal",
            "member_id": member_id,
        },
    )
    assert created.status_code == 201
    assert created.json()["member_id"] == member_id


def test_joint_code_conflicts(account: tuple[TestClient, str]) -> None:
    """The seeded joint scope keeps its code."""
    client, username = account
    sign_in(client, username)
    response = client.post(
        "/api/v1/scopes",
        headers=csrf(client),
        json={"code": "joint", "label": {"pt-PT": "Outra"}, "kind": "joint"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


def test_shares_must_sum_to_the_whole(account: tuple[TestClient, str]) -> None:
    """A joint scope's shares for one date add up to 10000 basis points."""
    client, username = account
    sign_in(client, username)
    first = _member(client, "Ada")
    second = _member(client, "Nia")
    listed = client.get("/api/v1/scopes", params={"limit": 200})
    joint = next(item for item in listed.json()["items"] if item["code"] == "joint")
    refused = client.put(
        f"/api/v1/scopes/{joint['id']}/shares",
        headers=csrf(client),
        json={
            "shares": [
                {"member_id": first, "share_bp": 1000, "valid_from": "2026-01-01"},
            ]
        },
    )
    assert refused.status_code == 422
    stored = client.put(
        f"/api/v1/scopes/{joint['id']}/shares",
        headers=csrf(client),
        json={
            "shares": [
                {"member_id": first, "share_bp": 6000, "valid_from": "2026-01-01"},
                {"member_id": second, "share_bp": 4000, "valid_from": "2026-01-01"},
            ]
        },
    )
    assert stored.status_code == 200
    assert stored.json()["shares"][0]["share_bp"] == 6000
