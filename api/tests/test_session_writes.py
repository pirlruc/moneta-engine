"""Reading a session writes rarely, and a sign-out in the middle is not an error."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from auth_support import Clock, database, database_url, settings_for, sign_in
from moneta.auth.service import resolve_user
from moneta.auth.tokens import SESSION_COOKIE, token_hash
from moneta.models.identity import Session as SessionRow


def _seen(client: TestClient) -> datetime:
    """Read when the client's session was last seen.

    Returns:
        The stored time.
    """
    settings = settings_for(database_url())
    digest = token_hash(settings.session_secret, client.cookies[SESSION_COOKIE])
    with database() as db:
        return db.scalars(
            select(SessionRow.last_seen_at).where(SessionRow.token_hash == digest)
        ).one()


def test_a_session_is_marked_seen_every_five_minutes_at_most(
    account: tuple[TestClient, str], clock: Clock
) -> None:
    """A second request within five minutes does not write."""
    client, username = account
    sign_in(client, username)
    first = _seen(client)
    clock.advance(minutes=4)
    assert client.get("/api/v1/auth/me").status_code == 200
    assert _seen(client) == first
    clock.advance(minutes=1)
    assert client.get("/api/v1/auth/me").status_code == 200
    assert _seen(client) == clock.moment


def test_a_sign_out_during_the_read_is_not_an_error(
    account: tuple[TestClient, str], clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The row is gone when the mark is written."""
    client, username = account
    sign_in(client, username)
    settings = settings_for(database_url())
    token = client.cookies[SESSION_COOKIE]
    clock.advance(minutes=10)
    with database() as db:
        real = db.get

        def get(entity: type, key: object) -> object:
            found = real(entity, key)
            if entity is not SessionRow:
                with database() as other:
                    other.execute(delete(SessionRow))
            return found

        monkeypatch.setattr(db, "get", get)
        assert resolve_user(db, settings, token, clock()) is not None
