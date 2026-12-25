"""Request checks that do not need middleware."""

from starlette.requests import Request
from starlette.responses import JSONResponse

from moneta.auth.tokens import hashes_match
from moneta.errors import problem

_MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def csrf_problem(request: Request, secret: str, stored: bytes) -> JSONResponse | None:
    """Return a refusal when a mutating request lacks a matching CSRF token."""
    if request.method not in _MUTATING:
        return None
    presented = request.headers.get("x-csrf-token", "")
    if not presented:
        return problem("csrf_required")
    if not hashes_match(secret, presented, stored):
        return problem("csrf_mismatch")
    return None
