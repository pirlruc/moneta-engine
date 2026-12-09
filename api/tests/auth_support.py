"""Sign-in over HTTP. Every refusal has its own response code."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from moneta.auth.throttle import LoginThrottle
from moneta.auth.tokens import CSRF_COOKIE
from moneta.models import (
    Allocation,
    AppUser,
    AuditLog,
    ReclassifyRun,
    Rule,
    RuleLint,
    RuleRevision,
    RuleStat,
)
from moneta.models.identity import Session as SessionRow
from moneta.settings import Settings

PHRASE = "correct horse battery"
SECRET = "s" * 32


class Clock:
    """A clock the tests move by hand."""

    def __init__(self) -> None:
        """Start at a fixed UTC instant."""
        self.moment = datetime(2026, 6, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        """Return the current instant."""
        return self.moment

    def advance(self, **kwargs: float) -> None:
        """Move the instant forward."""
        self.moment += timedelta(**kwargs)


def database_url() -> str:
    """Return a reachable test database URL.

    Returns:
        The URL pytest and the app should share.

    Raises:
        RuntimeError: Neither local address is accepting connections.
    """
    configured = os.environ.get("DATABASE_URL")
    if configured:
        return configured
    for host in ("localhost", "host.docker.internal"):
        try:
            with psycopg.connect(
                f"postgresql://moneta:moneta@{host}:54329/moneta",
                connect_timeout=2,
            ):
                return f"postgresql+psycopg://moneta:moneta@{host}:54329/moneta"
        except psycopg.OperationalError:
            continue
    message = "the test database is not accepting connections on port 54329"
    raise RuntimeError(message)


def settings_for(url: str) -> Settings:
    """Settings that pass startup and set Secure cookies."""
    return Settings(
        database_url=url,
        session_secret=SECRET,
        identifier_key=SECRET,
        bootstrap=True,
    )


def sign_in(client: TestClient, username: str, password: str = PHRASE) -> TestClient:
    """Sign in and keep the cookies on the client.

    Returns:
        The same client.
    """
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return client


def csrf(client: TestClient) -> dict[str, str]:
    """Return the CSRF header from the readable cookie.

    Returns:
        The header map.
    """
    token = client.cookies.get(CSRF_COOKIE, "")
    return {"X-CSRF-Token": token}


@pytest.fixture
def clock() -> Clock:
    """A clock that starts in June 2026."""
    return Clock()


@pytest.fixture
def account(clock: Clock) -> Iterator[tuple[TestClient, str]]:
    """A household of one user and a client bound to a fresh limiter."""
    from moneta.app import create_app
    from moneta.auth.service import create_user

    url = database_url()
    engine = create_engine(url)
    username = f"user-{uuid4().hex[:12]}"
    with Session(engine) as db:
        create_user(db, username=username, display_name="Ada", password=PHRASE)
    app = create_app(settings_for(url), throttle=LoginThrottle(clock), now=clock)
    with TestClient(app, base_url="https://testserver") as client:
        yield client, username
    with Session(engine) as db:
        user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
        _drop_user(db, user.id)
        db.commit()
    engine.dispose()


@contextmanager
def database() -> Iterator[Session]:
    """Open a session on the test database.

    Yields:
        The session.
    """
    engine = create_engine(database_url())
    with Session(engine) as db:
        try:
            yield db
            db.commit()
        finally:
            engine.dispose()


def _drop_user(db: Session, user_id: object) -> None:
    """Remove the rows a rule edit leaves behind, then the user."""
    owned = select(Rule.id).where(Rule.created_by == user_id)
    db.execute(delete(RuleStat).where(RuleStat.rule_id.in_(owned)))
    db.execute(delete(RuleLint).where(RuleLint.rule_id.in_(owned)))
    db.execute(delete(RuleRevision).where(RuleRevision.rule_id.in_(owned)))
    db.execute(delete(AuditLog).where(AuditLog.user_id == user_id))
    db.execute(delete(ReclassifyRun).where(ReclassifyRun.created_by == user_id))
    db.execute(
        update(Allocation)
        .where(Allocation.rule_id.in_(owned))
        .values(rule_id=None, rule_version=None)
    )
    db.execute(delete(Rule).where(Rule.created_by == user_id))
    db.execute(delete(SessionRow).where(SessionRow.user_id == user_id))
    db.execute(delete(AppUser).where(AppUser.id == user_id))
