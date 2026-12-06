"""The session routes accept a person and refuse everyone else."""

from fastapi.testclient import TestClient

from auth_support import PHRASE, sign_in
from moneta.auth.tokens import CSRF_COOKIE, SESSION_COOKIE


def test_health_does_not_require_a_session(account: tuple[TestClient, str]) -> None:
    """Health is public and says nothing about the database."""
    client, _username = account
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"


def test_ready_requires_a_session(account: tuple[TestClient, str]) -> None:
    """Readiness is not a public probe."""
    client, _username = account
    response = client.get("/api/v1/ready")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"


def test_login_sets_the_host_cookies(account: tuple[TestClient, str]) -> None:
    """A correct password sets the session and the readable CSRF cookie."""
    client, username = account
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PHRASE},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == username
    assert body["locale"] == "pt-PT"
    assert SESSION_COOKIE in response.cookies
    assert CSRF_COOKIE in response.cookies


def test_a_session_can_read_itself_and_readiness(account: tuple[TestClient, str]) -> None:
    """The session cookie unlocks the current user and readiness."""
    client, username = account
    sign_in(client, username)
    me = client.get("/api/v1/auth/me")
    ready = client.get("/api/v1/ready")
    assert me.status_code == 200
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}


def test_a_bad_password_and_an_unknown_user_share_one_code(
    account: tuple[TestClient, str],
) -> None:
    """The response does not say which of the two was wrong."""
    client, username = account
    bad = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "not-the-password"},
    )
    missing = client.post(
        "/api/v1/auth/login",
        json={"username": "nobody-at-all", "password": "not-the-password"},
    )
    assert bad.status_code == 401
    assert missing.status_code == 401
    assert bad.json()["code"] == missing.json()["code"] == "invalid_credentials"
