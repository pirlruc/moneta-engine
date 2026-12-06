"""Accounts over HTTP."""

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def test_create_account_on_the_joint_scope(account: tuple[TestClient, str]) -> None:
    """An account names a scope by code and never returns an identifier."""
    client, username = account
    sign_in(client, username)
    created = client.post(
        "/api/v1/accounts",
        headers=csrf(client),
        json={
            "name": "Conta",
            "kind": "checking",
            "institution": "Bank",
            "currency": "EUR",
            "default_scope_code": "joint",
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["currency"] == "EUR"
    assert "identifier" not in body
