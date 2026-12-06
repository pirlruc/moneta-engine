"""Session and CSRF tokens. Only hashes are stored."""

import hashlib
import hmac
import secrets

from starlette.responses import Response

from moneta.settings import Settings

SESSION_COOKIE = "__Host-moneta_session"
CSRF_COOKIE = "__Host-moneta_csrf"


def new_token() -> str:
    """Return a new URL-safe token."""
    return secrets.token_urlsafe(32)


def token_hash(secret: str, token: str) -> bytes:
    """Hash a token with the session secret.

    Returns:
        The HMAC-SHA256 digest.
    """
    return hmac.new(secret.encode(), token.encode(), hashlib.sha256).digest()


def hashes_match(secret: str, presented: str, stored: bytes) -> bool:
    """Compare a presented token with a stored hash in constant time.

    Returns:
        True when the HMAC of `presented` equals `stored`.
    """
    return hmac.compare_digest(token_hash(secret, presented), stored)


def set_auth_cookies(response: Response, settings: Settings, token: str, csrf: str) -> None:
    """Set the session and CSRF cookies."""
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
        max_age=max_age,
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
        max_age=max_age,
    )


def clear_auth_cookies(response: Response, *, secure: bool) -> None:
    """Remove the session and CSRF cookies."""
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        CSRF_COOKIE,
        path="/",
        secure=secure,
        httponly=False,
        samesite="strict",
    )
