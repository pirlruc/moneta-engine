"""Argon2id passwords. The verifier does not branch on whether the user exists."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_HASHER = PasswordHasher()
_DUMMY = _HASHER.hash("moneta-dummy-password")
_MIN_LENGTH = 12


def hash_password(password: str) -> str:
    """Hash a password with Argon2id.

    Returns:
        The PHC encoded hash.

    Raises:
        ValueError: The password is shorter than 12 characters.
    """
    if len(password) < _MIN_LENGTH:
        raise ValueError("password_too_short")
    return _HASHER.hash(password)


def password_matches(stored_hash: str | None, password: str) -> bool:
    """Check a password. A missing user still runs a verify.

    Returns:
        True when the hash matches the password.
    """
    candidate = stored_hash if stored_hash is not None else _DUMMY
    try:
        _HASHER.verify(candidate, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return stored_hash is not None
