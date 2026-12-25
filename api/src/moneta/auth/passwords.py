"""Argon2id passwords. The verifier does not branch on whether the user exists.

One hash takes 64 MiB, so two run at once and six more may wait. A caller past that is told
the service is busy.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_HASHER = PasswordHasher()
_DUMMY = _HASHER.hash("moneta-dummy-password")
_MIN_LENGTH = 12
_WAITING = threading.BoundedSemaphore(8)
_HASHING = threading.BoundedSemaphore(2)


class PasswordBusy(Exception):
    """Eight callers are already hashing or waiting to."""


@contextmanager
def _turn() -> Iterator[None]:
    """Wait for one of the two hashing places.

    Yields:
        Nothing, while the caller holds a place.

    Raises:
        PasswordBusy: The queue is full.
    """
    if not _WAITING.acquire(blocking=False):
        raise PasswordBusy
    try:
        with _HASHING:
            yield
    finally:
        _WAITING.release()


def hash_password(password: str) -> str:
    """Hash a password with Argon2id.

    Returns:
        The PHC encoded hash.

    Raises:
        ValueError: The password is shorter than 12 characters.
    """
    if len(password) < _MIN_LENGTH:
        raise ValueError("password_too_short")
    with _turn():
        return _HASHER.hash(password)


def needs_rehash(stored_hash: str) -> bool:
    """Return whether a hash was made with other parameters than the current ones."""
    return _HASHER.check_needs_rehash(stored_hash)


def rehash_password(password: str) -> str:
    """Hash a password that was already accepted, whatever its length.

    Returns:
        The PHC encoded hash.
    """
    with _turn():
        return _HASHER.hash(password)


def password_matches(stored_hash: str | None, password: str) -> bool:
    """Check a password. A missing user still runs a verify.

    Returns:
        True when the hash matches the password.
    """
    candidate = stored_hash if stored_hash is not None else _DUMMY
    try:
        with _turn():
            _HASHER.verify(candidate, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return stored_hash is not None
