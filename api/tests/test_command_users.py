"""`user create`, `disable`, and `reset-password`. The password arrives on standard input."""

import io
import sys
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from command_support import empty_database, fresh_database
from moneta.auth.passwords import password_matches
from moneta.entry import main
from moneta.models import AppUser, AuditLog
from moneta.models.identity import Session as SessionRow

__all__ = ["empty_database", "fresh_database"]

_PHRASE = "correct horse battery"
_WAITING = text(
    "SELECT count(*) FROM pg_stat_activity "
    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
)


@pytest.fixture(name="db")
def fixture_db(fresh_database: str) -> Iterator[Session]:
    """A session on an empty household."""
    engine = create_engine(fresh_database)
    with Session(engine) as db:
        yield db
    engine.dispose()


def _typed(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    """Put one line on standard input."""
    monkeypatch.setattr(sys, "stdin", io.StringIO(line))


def _create(monkeypatch: pytest.MonkeyPatch, name: str, password: str = _PHRASE) -> int:
    """Run `user create` with the password on standard input.

    Returns:
        The exit status.
    """
    _typed(monkeypatch, f"{password}\n")
    return main(("user", "create", name))


def _user(db: Session, name: str) -> AppUser:
    """Read one user as committed.

    Returns:
        The row.
    """
    db.rollback()
    return db.scalars(select(AppUser).where(AppUser.username == name)).one()


def test_a_created_user_has_the_typed_password(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the newline is removed, so spaces belong to the password."""
    assert _create(monkeypatch, "ada", "  twelve chars  ") == 0
    assert password_matches(_user(db, "ada").password_hash, "  twelve chars  ")


@pytest.mark.parametrize(
    "password", ["short", "x" * 201, "Household-Ada", ""], ids=["short", "long", "name", "none"]
)
def test_a_refused_password_returns_4(
    db: Session, monkeypatch: pytest.MonkeyPatch, password: str
) -> None:
    """The length is 12 to 200, and it is not the username."""
    assert _create(monkeypatch, "household-ada", password) == 4
    assert db.scalars(select(AppUser.id)).all() == []


def test_an_existing_or_blank_name_returns_4(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Names ignore case. A blank one, or one over 64 characters, is refused."""
    assert _create(monkeypatch, "ada") == 0
    assert _create(monkeypatch, "ADA") == 4
    assert _create(monkeypatch, "  ") == 4
    assert _create(monkeypatch, "a" * 65) == 4
    assert len(db.scalars(select(AppUser.id)).all()) == 1


@pytest.mark.parametrize(
    "words",
    [
        ("create",),
        ("create", "ada", _PHRASE),
        ("create", "--password"),
        ("reset-password", "ada", _PHRASE),
        ("enable", "ada"),
    ],
)
def test_a_password_argument_is_bad_usage(words: tuple[str, ...]) -> None:
    """An argument is visible to every process, so it is never read."""
    assert main(("user", *words)) == 2


def test_a_terminal_prompts_without_echo(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """On a terminal the line is read by the prompt that hides it."""
    terminal = io.StringIO()
    monkeypatch.setattr(terminal, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", terminal)
    monkeypatch.setattr("moneta.commands.users.getpass", lambda _prompt: _PHRASE)
    assert main(("user", "create", "ada")) == 0
    assert password_matches(_user(db, "ada").password_hash, _PHRASE)


def test_disable_ends_the_sessions_and_is_audited(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other user can still sign in."""
    assert _create(monkeypatch, "ada") == 0
    assert _create(monkeypatch, "bia") == 0
    _sign_in(db, "ada")

    assert main(("user", "disable", "ada")) == 0
    assert main(("user", "disable", "ada")) == 0

    assert _user(db, "ada").disabled_at is not None
    assert db.scalars(select(SessionRow.user_id)).all() == []
    audit = db.scalars(select(AuditLog).where(AuditLog.action == "disable")).all()
    assert [row.user_id for row in audit] == [None, None]


def test_the_last_active_user_stays(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Disabling would leave nobody who can sign in. A missing user is refused too."""
    assert _create(monkeypatch, "ada") == 0
    assert main(("user", "disable", "ada")) == 4
    assert main(("user", "disable", "nobody")) == 4
    assert _user(db, "ada").disabled_at is None


def test_two_commands_cannot_disable_the_last_two(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second one waits for the first and then finds itself the last."""
    assert _create(monkeypatch, "ada") == 0
    assert _create(monkeypatch, "bia") == 0
    db.scalars(select(AppUser.id).with_for_update()).all()
    db.scalars(select(AppUser).where(AppUser.username == "ada")).one().disabled_at = datetime.now(
        UTC
    )
    db.flush()
    pool = ThreadPoolExecutor(max_workers=1)
    second = pool.submit(main, ("user", "disable", "bia"))
    pool.shutdown(wait=False)
    _until_blocked(db, second)
    db.commit()

    assert second.result(10) == 4
    assert _user(db, "bia").disabled_at is None


def test_a_reset_password_replaces_it_and_ends_the_sessions(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old password stops working."""
    assert _create(monkeypatch, "ada") == 0
    _sign_in(db, "ada")
    _typed(monkeypatch, "another long phrase\n")

    assert main(("user", "reset-password", "ada")) == 0

    user = _user(db, "ada")
    assert password_matches(user.password_hash, "another long phrase")
    assert not password_matches(user.password_hash, _PHRASE)
    assert db.scalars(select(SessionRow.user_id)).all() == []
    assert db.scalars(select(AuditLog.action)).all() == ["reset_password"]
    _typed(monkeypatch, "another long phrase\n")
    assert main(("user", "reset-password", "nobody")) == 4


def test_a_user_command_needs_the_schema(
    empty_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a database that is not at head nothing is written."""
    assert _create(monkeypatch, "ada") == 6


def _sign_in(db: Session, name: str) -> None:
    """Store one live session."""
    now = datetime.now(UTC)
    db.add(
        SessionRow(
            token_hash=name.encode(),
            user_id=_user(db, name).id,
            csrf_hash=b"c",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now,
        )
    )
    db.commit()


def _until_blocked(db: Session, other: Future[int]) -> None:
    """Return when the other command waits for a lock, or has ended."""
    engine = create_engine(db.get_bind().engine.url, isolation_level="AUTOCOMMIT")
    with engine.connect() as watcher:
        while not other.done() and not watcher.scalar(_WAITING):
            continue
    engine.dispose()


def test_a_name_taken_between_the_look_and_the_insert_returns_4(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The unique name decides when two commands create it at once."""
    assert _create(monkeypatch, "ada") == 0
    monkeypatch.setattr("moneta.commands.users.find_user", lambda _db, _name: None)
    assert _create(monkeypatch, "ada") == 4
    assert len(db.scalars(select(AppUser.id)).all()) == 1
