"""Sign-in routes. Login is the only mutation that does not require CSRF."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from fastapi import FastAPI, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.auth.gate import client_ip, csrf_problem, refuse_large
from moneta.auth.payloads import LocaleBody, LoginBody, PasswordBody, UserView
from moneta.auth.service import (
    LoginDeps,
    attempt_login,
    change_password,
    drop_session,
    resolve_user,
    set_locale,
)
from moneta.auth.throttle import LoginThrottle
from moneta.auth.tokens import SESSION_COOKIE, clear_auth_cookies, set_auth_cookies
from moneta.errors import finish, problem
from moneta.settings import Settings

Clock = Callable[[], datetime]
Opener = Callable[[], DbSession]

_TITLES: dict[str, tuple[int, str]] = {
    "rate_limited": (429, "Too many sign-in attempts."),
    "locked": (429, "This account is temporarily locked."),
    "invalid_credentials": (401, "The username or password is wrong."),
    "disabled": (403, "This account is disabled."),
    "password_is_username": (422, "The password must not match the username."),
    "unauthenticated": (401, "Sign in."),
}


def _reject(code: str) -> JSONResponse:
    """Map a stable code to a problem response.

    Returns:
        The problem response for `code`.
    """
    status, title = _TITLES[code]
    return problem(status, code, title)


def signed_session(
    request: Request,
    open_db: Opener,
    settings: Settings,
    now: Clock,
) -> tuple[UserView, str] | JSONResponse:
    """Return the signed-in user and raw token, or a problem response."""
    token = request.cookies.get(SESSION_COOKIE, "")
    if not token:
        return problem(401, "unauthenticated", "Sign in.")
    with open_db() as db:
        found = resolve_user(db, settings, token, now())
    if found is None:
        return problem(401, "unauthenticated", "Sign in.")
    user, csrf_hash = found
    refused = csrf_problem(request, settings.session_secret, csrf_hash)
    if refused is not None:
        return refused
    return user, token


def _user_of(result: tuple[UserView, str] | JSONResponse) -> UserView | JSONResponse:
    """Drop the token when the caller only needs the user.

    Returns:
        The user, or the problem response already built.
    """
    if isinstance(result, JSONResponse):
        return result
    return result[0]


def _add_health(app: FastAPI) -> None:
    """Register the public health route."""

    @app.get("/api/v1/health")
    def health() -> Response:
        """Report that the process is up. This route does not touch the database.

        Returns:
            A JSON object with status ok.
        """
        return finish(JSONResponse({"status": "ok"}))


def _add_login(
    app: FastAPI,
    settings: Settings,
    open_db: Opener,
    throttle: LoginThrottle,
    now: Clock,
) -> None:
    """Register sign-in."""

    @app.post("/api/v1/auth/login", response_model=None)
    def login(body: LoginBody, request: Request) -> Response:
        """Sign in. An unknown user and a bad password share one response.

        Returns:
            The signed-in user, or a problem response.
        """
        large = refuse_large(request)
        if large is not None:
            return large
        with open_db() as db:
            outcome = attempt_login(
                db,
                LoginDeps(settings, throttle, now),
                username=body.username,
                password=body.password,
                ip=client_ip(request, trusted_proxy=settings.trusted_proxy),
            )
        if isinstance(outcome, str):
            return _reject(outcome)
        user, token, csrf = outcome
        response = JSONResponse(user.model_dump())
        set_auth_cookies(response, settings, token, csrf)
        return finish(response)


def _add_logout(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register sign-out."""

    @app.post("/api/v1/auth/logout", response_model=None)
    def logout(request: Request) -> Response:
        """End the current session.

        Returns:
            An empty response, or a problem response.
        """
        signed = signed_session(request, open_db, settings, now)
        if isinstance(signed, JSONResponse):
            return signed
        _user, token = signed
        with open_db() as db:
            drop_session(db, settings, token)
        response = Response(status_code=204)
        clear_auth_cookies(response, secure=settings.cookie_secure)
        return finish(response)


def _add_me(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the current-user route."""

    @app.get("/api/v1/auth/me")
    def me(request: Request) -> Response:
        """Return the signed-in user.

        Returns:
            The public user, or a problem response.
        """
        user = _user_of(signed_session(request, open_db, settings, now))
        if isinstance(user, JSONResponse):
            return user
        return finish(JSONResponse(user.model_dump()))


def _add_locale(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the locale change."""

    @app.patch("/api/v1/auth/me", response_model=None)
    def locale(body: LocaleBody, request: Request) -> Response:
        """Change the signed-in user's locale.

        Returns:
            The updated user, or a problem response.
        """
        user = _user_of(signed_session(request, open_db, settings, now))
        if isinstance(user, JSONResponse):
            return user
        with open_db() as db:
            updated = set_locale(db, UUID(user.id), body.locale)
        if updated is None:
            return _reject("unauthenticated")
        return finish(JSONResponse(updated.model_dump()))


def _add_password(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the password change."""

    @app.post("/api/v1/auth/password", response_model=None)
    def password(body: PasswordBody, request: Request) -> Response:
        """Change the password and end every session for this user.

        Returns:
            An empty response, or a problem response.
        """
        large = refuse_large(request)
        if large is not None:
            return large
        user = _user_of(signed_session(request, open_db, settings, now))
        if isinstance(user, JSONResponse):
            return user
        with open_db() as db:
            code = change_password(db, UUID(user.id), body.current_password, body.new_password)
        if code is not None:
            return _reject(code)
        response = Response(status_code=204)
        clear_auth_cookies(response, secure=settings.cookie_secure)
        return finish(response)


def add_auth_routes(
    app: FastAPI,
    settings: Settings,
    open_db: Opener,
    throttle: LoginThrottle,
    now: Clock,
) -> None:
    """Register the session routes."""
    _add_health(app)
    _add_login(app, settings, open_db, throttle, now)
    _add_logout(app, settings, open_db, now)
    _add_me(app, settings, open_db, now)
    _add_locale(app, settings, open_db, now)
    _add_password(app, settings, open_db, now)
