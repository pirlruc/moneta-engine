"""Users and their sessions."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session as DbSession

from moneta.auth.passwords import hash_password
from moneta.auth.payloads import UserView
from moneta.auth.tokens import new_token, token_hash
from moneta.models import AppUser
from moneta.models.identity import Session as SessionRow
from moneta.settings import Settings

_SEEN_EVERY = timedelta(minutes=5)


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
    found = view_of(user), row.csrf_hash
    if now - row.last_seen_at >= _SEEN_EVERY:
        _mark_seen(db, digest, now)
    return found


def _mark_seen(db: DbSession, digest: bytes, now: datetime) -> None:
    """Write when a session was last used. A session deleted meanwhile matches no row."""
    stmt = update(SessionRow).where(
        SessionRow.token_hash == digest, SessionRow.last_seen_at <= now - _SEEN_EVERY
    )
    db.execute(stmt.values(last_seen_at=now))
    db.commit()


def drop_session(db: DbSession, settings: Settings, token: str) -> None:
    """Delete the session for this token."""
    digest = token_hash(settings.session_secret, token)
    db.execute(delete(SessionRow).where(SessionRow.token_hash == digest))
    db.commit()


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
