"""The session and CSRF check every signed-in route starts with."""

from collections.abc import Callable
from datetime import datetime

from fastapi import Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse

from moneta.auth.gate import csrf_problem
from moneta.auth.payloads import UserView
from moneta.auth.service import resolve_user
from moneta.auth.tokens import cookie_names
from moneta.errors import problem
from moneta.settings import Settings

Clock = Callable[[], datetime]
Opener = Callable[[], DbSession]


def signed_session(
    request: Request,
    open_db: Opener,
    settings: Settings,
    now: Clock,
) -> tuple[UserView, str] | JSONResponse:
    """Return the signed-in user and raw token, or a problem response."""
    token = request.cookies.get(cookie_names(settings)[0], "")
    if not token:
        return problem("unauthenticated")
    with open_db() as db:
        found = resolve_user(db, settings, token, now())
    if found is None:
        return problem("unauthenticated")
    user, csrf_hash = found
    refused = csrf_problem(request, settings.session_secret, csrf_hash)
    if refused is not None:
        return refused
    return user, token
