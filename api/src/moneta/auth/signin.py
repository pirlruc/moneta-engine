"""Sign-in and password change, under one limiter.

A known and an unknown name go through the same queries, the same limiter, and one password
check. No database session is open while a password is hashed.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Text, cast, delete, func, select, update
from sqlalchemy.orm import Session as DbSession

from moneta.auth.passwords import (
    PasswordBusy,
    hash_password,
    needs_rehash,
    password_matches,
    rehash_password,
)
from moneta.auth.payloads import UserView
from moneta.auth.service import find_user, open_session, view_of
from moneta.auth.throttle import LoginThrottle, Refusal
from moneta.models import AppUser
from moneta.models.identity import Session as SessionRow
from moneta.settings import Settings

SignedIn = tuple[UserView, str, str]


@dataclass(frozen=True)
class SignInDeps:
    """The settings, limiter, clock, and database a password check needs."""

    settings: Settings
    throttle: LoginThrottle
    now: Callable[[], datetime]
    open_db: Callable[[], DbSession]


@dataclass(frozen=True, slots=True)
class Refused:
    """A stable error code, and the seconds to wait when that helps."""

    code: str
    retry_after: int | None = None


@dataclass(frozen=True, slots=True)
class _Seen:
    """What was read about a user before the password check."""

    name_key: str
    user_id: UUID | None = None
    stored: str | None = None
    disabled: bool = False


def sign_in(deps: SignInDeps, *, username: str, password: str, address: str) -> SignedIn | Refused:
    """Try to sign a user in.

    Returns:
        The user, token, and CSRF token, or why not.
    """
    seen = _seen_by_name(deps, username)
    refused = _checked(deps, seen, password, address)
    if refused is not None:
        return refused
    if seen.disabled:
        return Refused("disabled")
    return _open(deps, seen, password, address)


def change_password(
    deps: SignInDeps, user_id: UUID, *, current: str, new: str, address: str
) -> Refused | None:
    """Replace a password and drop every session, in one transaction.

    A wrong current password counts against the same limits as a wrong sign-in.

    Returns:
        Why not, or None when the password changed.
    """
    with deps.open_db() as db:
        user = db.get(AppUser, user_id)
        if user is None:
            return Refused("invalid_credentials")
        name = str(user.username)
        seen = _Seen(_folded(db, name), user_id, user.password_hash)
    refused = _checked(deps, seen, current, address)
    if refused is not None:
        return refused
    deps.throttle.succeed(seen.name_key, address)
    if new.casefold() == name.casefold():
        return Refused("password_is_username")
    return _replace(deps, seen, hash_password(new))


def _seen_by_name(deps: SignInDeps, username: str) -> _Seen:
    """Read a user by name, and the name as the database folds it.

    Returns:
        The record. Only the name key is set for an unknown user.
    """
    with deps.open_db() as db:
        name_key = _folded(db, username)
        user = find_user(db, username)
        if user is None:
            return _Seen(name_key)
        return _Seen(name_key, user.id, user.password_hash, user.disabled_at is not None)


def _folded(db: DbSession, username: str) -> str:
    """Return the name in the lower case the database compares it in."""
    return str(db.scalar(select(func.lower(cast(username, Text)))))


def _checked(deps: SignInDeps, seen: _Seen, password: str, address: str) -> Refused | None:
    """Count the attempt, then check the password.

    An attempt that could not be checked is taken back.

    Returns:
        Why the attempt is refused, or None when the password is right.
    """
    early = deps.throttle.begin(seen.name_key, address)
    if early is not None:
        return _refused(early)
    try:
        matched = password_matches(seen.stored, password)
    except BaseException:
        deps.throttle.cancel(seen.name_key, address)
        raise
    if matched:
        return None
    lock = deps.throttle.fail(seen.name_key, address)
    return Refused("invalid_credentials") if lock is None else _refused(lock)


def _refused(refusal: Refusal) -> Refused:
    """Carry a limiter refusal to the route.

    Returns:
        The same code and wait.
    """
    return Refused(refusal.code, refusal.retry_after)


def _open(deps: SignInDeps, seen: _Seen, password: str, address: str) -> SignedIn | Refused:
    """Store a session if the user is still as the password check saw them.

    The row lock makes a password change wait, so that it then deletes this session too.

    Returns:
        The user, token, and CSRF token, or `invalid_credentials`.
    """
    replacement = _newer_hash(seen.stored, password)
    with deps.open_db() as db:
        stmt = select(AppUser).where(
            AppUser.id == seen.user_id,
            AppUser.password_hash == seen.stored,
            AppUser.disabled_at.is_(None),
        )
        shared = replacement is None
        user = db.scalars(stmt.with_for_update(read=shared, key_share=not shared)).first()
        if user is None:
            return Refused("invalid_credentials")
        if replacement is not None:
            user.password_hash = replacement
        token, csrf = open_session(db, deps.settings, user, deps.now())
        deps.throttle.succeed(seen.name_key, address)
        return view_of(user), token, csrf


def _newer_hash(stored: str | None, password: str) -> str | None:
    """Hash the password again when its stored hash has old parameters.

    Returns:
        The new hash, or None when there is nothing to do or no room to do it now.
    """
    if stored is None or not needs_rehash(stored):
        return None
    try:
        return rehash_password(password)
    except PasswordBusy:
        return None


def _replace(deps: SignInDeps, seen: _Seen, replacement: str) -> Refused | None:
    """Write the new hash over the one that was checked, and delete the sessions.

    Returns:
        `invalid_credentials` when the password changed meanwhile, otherwise None.
    """
    with deps.open_db() as db:
        stmt = (
            update(AppUser)
            .where(AppUser.id == seen.user_id, AppUser.password_hash == seen.stored)
            .values(password_hash=replacement)
            .returning(AppUser.id)
        )
        if db.scalar(stmt) is None:
            return Refused("invalid_credentials")
        db.execute(delete(SessionRow).where(SessionRow.user_id == seen.user_id))
        db.commit()
    return None
