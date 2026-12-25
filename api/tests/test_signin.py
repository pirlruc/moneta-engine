"""Sign-in treats a known and an unknown user alike, and keeps argon2 within bounds."""

import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from auth_support import PHRASE, Clock, csrf, database, sign_in
from moneta.auth import passwords
from moneta.models import AppUser
from moneta.models.identity import Session as SessionRow

_LOGIN = "/api/v1/auth/login"
_WRONG = "not-the-password"


def _try(client: TestClient, username: str, password: str = _WRONG) -> tuple[int, str]:
    """Sign in once.

    Returns:
        The status code and the problem code.
    """
    sent = client.post(_LOGIN, json={"username": username, "password": password})
    return sent.status_code, str(sent.json().get("code"))


def test_a_known_and_an_unknown_user_get_the_same_answers(
    account: tuple[TestClient, str], clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same statuses in the same order, and the hash runs every time."""
    client, username = account
    verified: list[str] = []
    real = passwords.password_matches

    def counted(stored: str | None, password: str) -> bool:
        verified.append(password)
        return real(stored, password)

    monkeypatch.setattr("moneta.auth.signin.password_matches", counted)
    known = [_try(client, username) for _ in range(6)]
    assert len(verified) == 5
    clock.advance(minutes=2)
    name = f"nobody-{uuid4().hex[:8]}"
    unknown = [_try(client, name) for _ in range(6)]
    assert known == unknown
    assert known[4] == (429, "locked")
    assert len(verified) == 10


def test_a_lock_from_one_address_leaves_the_others(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner signs in while a stranger is locked out."""
    client, username = account
    seen = ["198.51.100.1"]
    monkeypatch.setattr("moneta.auth.routes.client_address", lambda *_: seen[0])
    for _ in range(5):
        _try(client, username)
    assert _try(client, username, PHRASE)[0] == 429
    seen[0] = "198.51.100.2"
    assert _try(client, username, PHRASE)[0] == 200


def test_a_refusal_says_when_to_come_back(account: tuple[TestClient, str]) -> None:
    """429 carries `Retry-After` in seconds."""
    client, username = account
    for _ in range(4):
        _try(client, username)
    sent = client.post(_LOGIN, json={"username": username, "password": _WRONG})
    assert (sent.status_code, sent.headers["retry-after"]) == (429, "60")


def test_the_name_is_folded_as_the_database_folds_it(
    account: tuple[TestClient, str], clock: Clock
) -> None:
    """`İ` is `i` to PostgreSQL and not to Python, so the key comes from PostgreSQL."""
    client, _username = account
    name = f"vitor-{uuid4().hex[:8]}"
    for _ in range(4):
        _try(client, name)
    assert _try(client, name.replace("i", "\u0130")) == (429, "locked")


def test_at_most_two_passwords_are_verified_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ten threads ask, two work, and the rest wait or are sent away."""
    running: list[int] = []
    most: list[int] = []
    gate = threading.Event()

    def slow(_self: PasswordHasher, _hash: str, _password: str) -> bool:
        running.append(1)
        most.append(len(running))
        gate.wait(timeout=0.2)
        running.pop()
        return True

    monkeypatch.setattr(PasswordHasher, "verify", slow)

    def ask(_number: int) -> str:
        try:
            passwords.password_matches(None, "x")
        except passwords.PasswordBusy:
            return "busy"
        return "done"

    with ThreadPoolExecutor(10) as pool:
        answers = list(pool.map(ask, range(10)))
    assert max(most) == 2
    assert answers.count("done") >= 8


def test_a_full_hash_gate_answers_busy_and_counts_nothing(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """503 with `Retry-After`, and the refused attempts do not lock the user."""
    client, username = account
    with _no_room(monkeypatch):
        for _ in range(4):
            sent = client.post(_LOGIN, json={"username": username, "password": PHRASE})
            assert (sent.status_code, sent.json()["code"]) == (503, "busy")
            assert sent.headers["retry-after"] == "1"
    assert _try(client, username)[0] == 401


@contextmanager
def _no_room(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Close the hash gate.

    Yields:
        Nothing, while the gate is full.
    """
    with monkeypatch.context() as patch:
        patch.setattr(passwords, "_WAITING", threading.BoundedSemaphore(1))
        passwords._WAITING.acquire()
        yield


def test_ten_attempts_at_once_verify_at_most_five_times(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The attempt is counted before the password is checked."""
    client, username = account
    verified: list[int] = []
    real = passwords.password_matches

    def counted(stored: str | None, password: str) -> bool:
        verified.append(1)
        return real(stored, password)

    monkeypatch.setattr("moneta.auth.signin.password_matches", counted)
    with ThreadPoolExecutor(10) as pool:
        answers = list(pool.map(lambda _n: _try(client, username)[0], range(10)))
    assert len(verified) <= 5
    assert set(answers) <= {401, 429, 503}


def test_the_sixth_wrong_current_password_is_refused(
    account: tuple[TestClient, str], clock: Clock
) -> None:
    """A stolen session cannot guess the password without limit."""
    client, username = account
    sign_in(client, username)
    statuses = []
    for _ in range(6):
        clock.advance(seconds=13)
        sent = client.post(
            "/api/v1/auth/password",
            json={"current_password": _WRONG, "new_password": "a-different-secret"},
            headers=csrf(client),
        )
        statuses.append(sent.status_code)
    assert statuses == [401, 401, 401, 401, 429, 429]


def test_a_login_that_overlaps_a_password_change_leaves_no_session(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The password was verified, then changed, before the session was written."""
    client, username = account
    real = passwords.password_matches

    def then_changed(stored: str | None, password: str) -> bool:
        found = real(stored, password)
        with database() as db:
            user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
            user.password_hash = passwords.hash_password("a-different-secret")
        return found

    monkeypatch.setattr("moneta.auth.signin.password_matches", then_changed)
    assert _try(client, username, PHRASE) == (401, "invalid_credentials")
    assert _sessions(username) == 0


def test_an_old_hash_is_replaced_at_sign_in(account: tuple[TestClient, str]) -> None:
    """The dummy hash has the current parameters, so a stored one must too."""
    client, username = account
    weak = PasswordHasher(time_cost=1, memory_cost=8192).hash(PHRASE)
    with database() as db:
        user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
        user.password_hash = weak
    sign_in(client, username)
    with database() as db:
        stored = db.scalars(select(AppUser.password_hash).where(AppUser.username == username)).one()
    assert stored != weak
    assert not passwords.needs_rehash(stored)


def test_a_busy_rehash_still_signs_in(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Replacing an old hash can wait for the next sign-in."""
    client, username = account
    weak = PasswordHasher(time_cost=1, memory_cost=8192).hash(PHRASE)
    with database() as db:
        user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
        user.password_hash = weak

    def busy(_password: str) -> str:
        raise passwords.PasswordBusy

    monkeypatch.setattr("moneta.auth.signin.rehash_password", busy)
    sign_in(client, username)
    with database() as db:
        stored = db.scalars(select(AppUser.password_hash).where(AppUser.username == username)).one()
    assert stored == weak


def test_a_change_that_overlaps_another_is_refused(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new password is written only over the one that was checked."""
    client, username = account
    sign_in(client, username)
    real = passwords.hash_password

    def then_changed(password: str) -> str:
        replacement = real(password)
        with database() as db:
            user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
            user.password_hash = real("changed-somewhere-else")
        return replacement

    monkeypatch.setattr("moneta.auth.signin.hash_password", then_changed)
    sent = client.post(
        "/api/v1/auth/password",
        json={"current_password": PHRASE, "new_password": "a-different-secret"},
        headers=csrf(client),
    )
    assert (sent.status_code, sent.json()["code"]) == (401, "invalid_credentials")
    assert _sessions(username) == 1


def _sessions(username: str) -> int:
    """Count the sessions of one user.

    Returns:
        The count.
    """
    with database() as db:
        stmt = (
            select(func.count())
            .select_from(SessionRow)
            .join(AppUser, AppUser.id == SessionRow.user_id)
            .where(AppUser.username == username)
        )
        return int(db.scalar(stmt) or 0)
