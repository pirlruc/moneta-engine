"""Request checks that do not need middleware."""

from starlette.requests import Request
from starlette.responses import JSONResponse

from moneta.auth.tokens import hashes_match
from moneta.errors import problem

_MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_MAX_BODY = 1_000_000


def client_ip(request: Request, *, trusted_proxy: bool) -> str:
    """Return the client address. A forwarded header counts only behind a trusted proxy.

    Returns:
        The address used for the login rate limit.
    """
    if trusted_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",", 1)[0].strip()
    if request.client is None:
        return "unknown"
    return request.client.host


def refuse_large(request: Request) -> JSONResponse | None:
    """Return a refusal when Content-Length exceeds one megabyte."""
    raw = request.headers.get("content-length")
    if raw is not None and raw.isdigit() and int(raw) > _MAX_BODY:
        return problem(413, "body_too_large", "The body is too large.")
    return None


def csrf_problem(request: Request, secret: str, stored: bytes) -> JSONResponse | None:
    """Return a refusal when a mutating request lacks a matching CSRF token."""
    if request.method not in _MUTATING:
        return None
    presented = request.headers.get("x-csrf-token", "")
    if not presented:
        return problem(403, "csrf_required", "The CSRF header is required.")
    if not hashes_match(secret, presented, stored):
        return problem(403, "csrf_mismatch", "The CSRF token does not match.")
    return None
