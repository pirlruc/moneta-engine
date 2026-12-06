"""Profile changes: locale, password, and a disabled account."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from auth_support import PHRASE, csrf, database_url, sign_in
from moneta.models import AppUser


def test_locale_accepts_only_the_two_tags(account: tuple[TestClient, str]) -> None:
    """Locale is limited to pt-PT and en."""
    client, username = account
    sign_in(client, username)
    rejected = client.patch(
        "/api/v1/auth/me",
        json={"locale": "fr"},
        headers=csrf(client),
    )
    updated = client.patch(
        "/api/v1/auth/me",
        json={"locale": "en"},
        headers=csrf(client),
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "invalid_body"
    assert updated.status_code == 200
    assert updated.json()["locale"] == "en"


def test_a_new_password_ends_the_session(account: tuple[TestClient, str]) -> None:
    """The password must not be the username, and a change signs the user out."""
    client, username = account
    sign_in(client, username)
    same = client.post(
        "/api/v1/auth/password",
        json={"current_password": PHRASE, "new_password": username},
        headers=csrf(client),
    )
    changed = client.post(
        "/api/v1/auth/password",
        json={"current_password": PHRASE, "new_password": "a-different-secret"},
        headers=csrf(client),
    )
    me = client.get("/api/v1/auth/me")
    again = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "a-different-secret"},
    )
    assert same.status_code == 422
    assert same.json()["code"] == "password_is_username"
    assert changed.status_code == 204
    assert me.status_code == 401
    assert again.status_code == 200


def test_a_disabled_user_is_forbidden(account: tuple[TestClient, str]) -> None:
    """A correct password still refuses a disabled account."""
    client, username = account
    engine = create_engine(database_url())
    with Session(engine) as db:
        user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
        user.disabled_at = datetime.now(UTC)
        db.commit()
    engine.dispose()
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PHRASE},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "disabled"


def test_a_wrong_current_password_does_not_change_it(account: tuple[TestClient, str]) -> None:
    """The current password is checked before the hash is replaced."""
    client, username = account
    sign_in(client, username)
    response = client.post(
        "/api/v1/auth/password",
        json={"current_password": "not-the-password", "new_password": "a-different-secret"},
        headers=csrf(client),
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"
