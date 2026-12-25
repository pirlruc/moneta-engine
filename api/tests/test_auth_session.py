"""Session expiry, readiness, and the default clock."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from auth_support import PHRASE, Clock, database_url, settings_for, sign_in
from moneta.app import create_app
from moneta.auth.service import set_locale, utc_now
from moneta.auth.signin import Refused, SignInDeps, change_password
from moneta.auth.throttle import LoginThrottle
from moneta.auth.tokens import SESSION_COOKIE
from moneta.models import AppUser


def test_an_expired_or_unknown_session_is_rejected(
    account: tuple[TestClient, str],
    clock: Clock,
) -> None:
    """A cookie that does not name a live session is unsigned."""
    client, username = account
    client.cookies.set(SESSION_COOKIE, "not-a-real-session")
    assert client.get("/api/v1/auth/me").status_code == 401
    sign_in(client, username)
    clock.advance(hours=13)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_a_disabled_session_is_rejected(account: tuple[TestClient, str]) -> None:
    """Disabling a user ends the session that was already issued."""
    client, username = account
    sign_in(client, username)
    engine = create_engine(database_url())
    with Session(engine) as db:
        user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
        user.disabled_at = datetime.now(UTC)
        db.commit()
    engine.dispose()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_password_and_locale_require_a_session(account: tuple[TestClient, str]) -> None:
    """Unsigned mutations are refused before the body is applied."""
    client, _username = account
    locale = client.patch("/api/v1/auth/me", json={"locale": "en"})
    password = client.post(
        "/api/v1/auth/password",
        json={"current_password": PHRASE, "new_password": "a-different-secret"},
    )
    assert locale.status_code == 401
    assert password.status_code == 401


def test_ready_reports_pending_and_unavailable(
    account: tuple[TestClient, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Readiness distinguishes a lagging migration from a database fault."""
    client, username = account
    sign_in(client, username)
    monkeypatch.setattr("moneta.app._at_head", lambda _db: False)
    pending = client.get("/api/v1/ready")
    assert pending.status_code == 503
    assert pending.json()["code"] == "migrations_pending"

    def down(_db: object) -> bool:
        """Raise the error a lost database connection would raise."""
        raise SQLAlchemyError

    monkeypatch.setattr("moneta.app._at_head", down)
    unavailable = client.get("/api/v1/ready")
    assert unavailable.status_code == 503
    assert unavailable.json()["code"] == "database_unavailable"


def test_a_missing_user_cannot_be_updated() -> None:
    """A deleted user is not a successful password or locale change."""
    engine = create_engine(database_url())
    missing = uuid4()
    with Session(engine) as db:
        assert set_locale(db, missing, "en") is None
    deps = SignInDeps(
        settings_for(database_url()), LoginThrottle(utc_now), utc_now, lambda: Session(engine)
    )
    refused = change_password(deps, missing, current=PHRASE, new="a-different-secret", address="a")
    assert refused == Refused("invalid_credentials")
    engine.dispose()
    assert utc_now().tzinfo is not None


def test_the_default_clock_can_sign_in(account: tuple[TestClient, str]) -> None:
    """Omitting the clock uses UTC and still opens a session."""
    _client, username = account
    app = create_app(settings_for(database_url()))
    with TestClient(app, base_url="https://testserver") as fresh:
        response = fresh.post(
            "/api/v1/auth/login",
            json={"username": username, "password": PHRASE},
        )
    assert response.status_code == 200
