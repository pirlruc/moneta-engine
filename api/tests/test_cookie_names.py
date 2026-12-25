"""Without secure cookies the `__Host-` prefix would make a browser drop them."""

from fastapi.testclient import TestClient

from auth_support import PHRASE, database_url, settings_for
from moneta.app import create_app


def test_plain_cookies_have_plain_names(account: tuple[TestClient, str]) -> None:
    """Sign-in sets the plain names, the session works, and sign-out clears them."""
    _client, username = account
    settings = settings_for(database_url()).model_copy(update={"cookie_secure": False})
    with TestClient(create_app(settings)) as client:
        signed = client.post("/api/v1/auth/login", json={"username": username, "password": PHRASE})
        assert signed.status_code == 200
        assert set(signed.cookies) == {"moneta_session", "moneta_csrf"}
        assert client.get("/api/v1/auth/me").status_code == 200
        headers = {"X-CSRF-Token": client.cookies.get("moneta_csrf", "")}
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
        assert not client.cookies


def test_only_the_active_pair_is_read(account: tuple[TestClient, str]) -> None:
    """A secure deployment ignores a cookie with the plain name."""
    client, username = account
    signed = client.post("/api/v1/auth/login", json={"username": username, "password": PHRASE})
    token = signed.cookies["__Host-moneta_session"]
    client.cookies.clear()
    client.cookies.set("moneta_session", token)
    assert client.get("/api/v1/auth/me").status_code == 401
