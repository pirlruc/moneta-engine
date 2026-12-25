"""`user create`, `disable`, and `reset-password`. A password comes from standard input."""

import sys
from datetime import UTC, datetime
from getpass import getpass
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from moneta.auth.passwords import hash_password
from moneta.auth.service import create_user, find_user
from moneta.commands import OK, REFUSED, USAGE, Refused
from moneta.commands.database import at_head, database_settings
from moneta.models import AppUser, AuditLog
from moneta.models.identity import Session as SessionRow

_SHORTEST = 12
_LONGEST = 200
_NAME = 64


def run(args: tuple[str, ...]) -> int:
    """Run one of the user commands.

    Returns:
        Zero when the change is stored.

    Raises:
        Refused: The command is not one of the three.
    """
    actions = {"create": create, "disable": disable, "reset-password": reset_password}
    action = actions.get(args[0]) if args else None
    if action is None:
        raise Refused(USAGE, "user takes create, disable, or reset-password")
    return action(args[1:])


def create(args: tuple[str, ...]) -> int:
    """Add a person who can sign in.

    Returns:
        Zero when the user exists now.

    Raises:
        Refused: The arguments are wrong, the name is taken, or the password is refused.
    """
    username = _name(args, "user create")
    url = database_settings().database_url
    password = _password(username)
    with at_head(url) as engine, DbSession(engine) as db:
        if find_user(db, username) is not None:
            raise Refused(REFUSED, "user_exists")
        try:
            create_user(db, username=username, display_name=username, password=password)
        except IntegrityError:
            raise Refused(REFUSED, "user_exists") from None
    print("created")
    return OK


def disable(args: tuple[str, ...]) -> int:
    """Stop a person from signing in, and end their sessions.

    Returns:
        Zero when the user is disabled.

    Raises:
        Refused: The arguments are wrong, the user is missing, or nobody else could sign in.
    """
    username = _name(args, "user disable")
    with at_head(database_settings().database_url) as engine, DbSession(engine) as db:
        active = _lock_active(db)
        user = _existing(db, username)
        if active == [user.id]:
            raise Refused(REFUSED, "last_active_user")
        if user.disabled_at is None:
            user.disabled_at = datetime.now(UTC)
        _end_sessions(db, user.id, "disable")
        db.commit()
    print("disabled")
    return OK


def reset_password(args: tuple[str, ...]) -> int:
    """Replace a password and end the sessions of that user.

    Wrong arguments, a missing user, and a refused password end the command.

    Returns:
        Zero when the password changed.
    """
    username = _name(args, "user reset-password")
    url = database_settings().database_url
    hashed = hash_password(_password(username))
    with at_head(url) as engine, DbSession(engine) as db:
        user = _existing(db, username)
        user.password_hash = hashed
        _end_sessions(db, user.id, "reset_password")
        db.commit()
    print("password_reset")
    return OK


def _name(args: tuple[str, ...], command: str) -> str:
    """Read the one argument. A second one could be a password, so it is refused.

    Returns:
        The username.

    Raises:
        Refused: There is not exactly one name of 1 to 64 characters.
    """
    if len(args) != 1 or args[0].startswith("-"):
        raise Refused(USAGE, f"{command} takes a username and nothing else")
    if not args[0].strip() or len(args[0]) > _NAME:
        raise Refused(REFUSED, "invalid_username")
    return args[0]


def _password(username: str) -> str:
    """Read one line from standard input, or prompt without echo on a terminal.

    Returns:
        The password, without the newline that ended it.

    Raises:
        Refused: The length is outside 12 to 200, or it is the username.
    """
    if sys.stdin.isatty():
        secret = getpass("password: ")
    else:
        secret = sys.stdin.readline().removesuffix("\n")
    if not _SHORTEST <= len(secret) <= _LONGEST:
        raise Refused(REFUSED, "password_length")
    if secret.casefold() == username.casefold():
        raise Refused(REFUSED, "password_is_username")
    return secret


def _existing(db: DbSession, username: str) -> AppUser:
    """Find the user.

    Returns:
        The row.

    Raises:
        Refused: There is no such user.
    """
    user = find_user(db, username)
    if user is None:
        raise Refused(REFUSED, "unknown_user")
    return user


def _lock_active(db: DbSession) -> list[UUID]:
    """Lock the users who can sign in, so that two commands cannot disable the last two.

    Returns:
        Their ids.
    """
    stmt = select(AppUser.id).where(AppUser.disabled_at.is_(None)).order_by(AppUser.id)
    return list(db.scalars(stmt.with_for_update()))


def _end_sessions(db: DbSession, user_id: UUID, action: str) -> None:
    """Delete the sessions of a user and record the command. No person is named as actor."""
    db.execute(delete(SessionRow).where(SessionRow.user_id == user_id))
    db.add(AuditLog(user_id=None, entity="app_user", entity_id=user_id, action=action, diff={}))
