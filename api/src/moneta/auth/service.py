"""Session lookup and the sign-in decisions."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from moneta.auth.passwords import hash_password, password_matches
from moneta.auth.payloads import UserView
from moneta.auth.throttle import LoginThrottle
from moneta.auth.tokens import new_token, token_hash
from moneta.models import AppUser
from moneta.models.identity import Session as SessionRow
from moneta.settings import Settings


def view_of(user: AppUser) -> UserView:
    """Copy the public fields of a user.

    Returns:
        A view that does not hold the password hash.
    """
    return UserView(
        id=str(user.id),
        username=str(user.username),
        display_name=user.display_name,
        locale=user.locale,
    )


def find_user(db: DbSession, username: str) -> AppUser | None:
    """Return the user with this username, or None."""
    return db.scalar(select(AppUser).where(AppUser.username == username))


def create_user(
    db: DbSession,
    *,
    username: str,
    display_name: str,
    password: str,
    locale: str = "pt-PT",
) -> UserView:
    """Insert a user. There is no public registration route.

    Returns:
        The public view of the new user.
    """
    user = AppUser(
        username=username,
        display_name=display_name,
        password_hash=hash_password(password),
        locale=locale,
    )
    db.add(user)
    db.commit()
    return view_of(user)


def open_session(
    db: DbSession,
    settings: Settings,
    user: AppUser,
    now: datetime,
) -> tuple[str, str]:
    """Store a session and return the raw token and CSRF token.

    Returns:
        The token and the CSRF token. Only their hashes are stored.
    """
    token = new_token()
    csrf = new_token()
    expires = now + timedelta(hours=settings.session_ttl_hours)
    db.add(
        SessionRow(
            token_hash=token_hash(settings.session_secret, token),
            user_id=user.id,
            csrf_hash=token_hash(settings.session_secret, csrf),
            expires_at=expires,
            last_seen_at=now,
        )
    )
    db.commit()
    return token, csrf


def resolve_user(
    db: DbSession,
    settings: Settings,
    token: str,
    now: datetime,
) -> tuple[UserView, bytes] | None:
    """Return the session's user and CSRF hash when the token is live."""
    digest = token_hash(settings.session_secret, token)
    row = db.get(SessionRow, digest)
    if row is None or row.expires_at <= now:
        return None
    user = db.get(AppUser, row.user_id)
    if user is None or user.disabled_at is not None:
        return None
    csrf_hash = row.csrf_hash
    row.last_seen_at = now
    db.commit()
    return view_of(user), csrf_hash


def drop_session(db: DbSession, settings: Settings, token: str) -> None:
    """Delete the session for this token."""
    digest = token_hash(settings.session_secret, token)
    db.execute(delete(SessionRow).where(SessionRow.token_hash == digest))
    db.commit()


def drop_user_sessions(db: DbSession, user_id: UUID) -> None:
    """Delete every session for a user after a password change."""
    db.execute(delete(SessionRow).where(SessionRow.user_id == user_id))
    db.commit()


@dataclass(frozen=True)
class LoginDeps:
    """The clock, limiter, and secrets a sign-in needs."""

    settings: Settings
    throttle: LoginThrottle
    now: Callable[[], datetime]


def attempt_login(
    db: DbSession,
    deps: LoginDeps,
    *,
    username: str,
    password: str,
    ip: str,
) -> tuple[UserView, str, str] | str:
    """Try to sign a user in.

    Returns:
        The user, token, and CSRF token, or a stable error code.
    """
    user = find_user(db, username)
    if user is not None and deps.throttle.locked_until(str(user.username)) is not None:
        return "locked"
    if deps.throttle.ip_blocked(ip):
        return "rate_limited"
    stored = None if user is None else user.password_hash
    matched = password_matches(stored, password)
    if user is None or not matched:
        return _failed(deps.throttle, user)
    if user.disabled_at is not None:
        return "disabled"
    deps.throttle.clear(str(user.username))
    token, csrf = open_session(db, deps.settings, user, deps.now())
    return view_of(user), token, csrf


def _failed(throttle: LoginThrottle, user: AppUser | None) -> str:
    """Count a bad password. The fifth failure locks the account.

    Returns:
        `locked` or `invalid_credentials`.
    """
    if user is not None and throttle.record_failure(str(user.username)) is not None:
        return "locked"
    return "invalid_credentials"


def change_password(db: DbSession, user_id: UUID, current: str, new: str) -> str | None:
    """Replace a password and drop every session.

    Returns:
        An error code, or None when the password changed.
    """
    user = db.get(AppUser, user_id)
    if user is None:
        return "invalid_credentials"
    if not password_matches(user.password_hash, current):
        return "invalid_credentials"
    if new.casefold() == str(user.username).casefold():
        return "password_is_username"
    user.password_hash = hash_password(new)
    db.commit()
    drop_user_sessions(db, user_id)
    return None


def set_locale(db: DbSession, user_id: UUID, locale: str) -> UserView | None:
    """Store a locale of pt-PT or en.

    Returns:
        The updated view, or None when the user is gone.
    """
    user = db.get(AppUser, user_id)
    if user is None:
        return None
    user.locale = locale
    db.commit()
    return view_of(user)


def utc_now() -> datetime:
    """Return the current UTC time."""
    return datetime.now(UTC)
