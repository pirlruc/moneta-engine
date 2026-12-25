"""Sign-in routes. Login is the only mutation that does not require CSRF."""

from collections.abc import Callable
from uuid import UUID

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, Response

from moneta.auth.client_address import client_address, limit_key
from moneta.auth.passwords import PasswordBusy
from moneta.auth.payloads import LocaleBody, LoginBody, PasswordBody, UserView
from moneta.auth.service import drop_session, set_locale
from moneta.auth.signed import Clock, Opener, signed_session
from moneta.auth.signin import Refused, SignInDeps, change_password, sign_in
from moneta.auth.throttle import LoginThrottle
from moneta.auth.tokens import clear_auth_cookies, set_auth_cookies
from moneta.errors import finish, problem
from moneta.http import send
from moneta.schemas.base import StatusView
from moneta.settings import Settings

# What logout and a password change send. The document keeps its old `200` beside it.
_NO_CONTENT: dict[int | str, dict[str, object]] = {204: {"description": "Done. No body."}}


def _unless_busy[T](check: Callable[[], T]) -> T | Refused:
    """Run a password check, and say to come back when too many are running.

    Returns:
        What `check` returned, or the `busy` refusal.
    """
    try:
        return check()
    except PasswordBusy:
        return Refused("busy", retry_after=1)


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

    @app.get("/api/v1/health", response_model=StatusView)
    def health() -> Response:
        """Report that the process is up. This route does not touch the database.

        Returns:
            A JSON object with status ok.
        """
        return send(StatusView, {"status": "ok"})


def _add_login(app: FastAPI, deps: SignInDeps) -> None:
    """Register sign-in."""

    @app.post("/api/v1/auth/login", response_model=UserView)
    def login(body: LoginBody, request: Request) -> Response:
        """Sign in. An unknown user and a bad password share one response.

        Returns:
            The signed-in user, or a problem response.
        """
        address = limit_key(client_address(request, deps.settings))
        outcome = _unless_busy(
            lambda: sign_in(deps, username=body.username, password=body.password, address=address)
        )
        if isinstance(outcome, Refused):
            return problem(outcome.code, retry_after=outcome.retry_after)
        user, token, csrf = outcome
        response = send(UserView, user.model_dump())
        set_auth_cookies(response, deps.settings, token, csrf)
        return response


def _add_logout(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register sign-out."""

    @app.post("/api/v1/auth/logout", response_model=None, responses=_NO_CONTENT)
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
        clear_auth_cookies(response, settings)
        return finish(response)


def _add_me(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the current-user route."""

    @app.get("/api/v1/auth/me", response_model=UserView)
    def me(request: Request) -> Response:
        """Return the signed-in user.

        Returns:
            The public user, or a problem response.
        """
        user = _user_of(signed_session(request, open_db, settings, now))
        if isinstance(user, JSONResponse):
            return user
        return send(UserView, user.model_dump())


def _add_locale(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the locale change."""

    @app.patch("/api/v1/auth/me", response_model=UserView)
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
            return problem("unauthenticated")
        return send(UserView, updated.model_dump())


def _add_password(app: FastAPI, deps: SignInDeps) -> None:
    """Register the password change."""

    @app.post("/api/v1/auth/password", response_model=None, responses=_NO_CONTENT)
    def password(body: PasswordBody, request: Request) -> Response:
        """Change the password and end every session for this user.

        Returns:
            An empty response, or a problem response.
        """
        user = _user_of(signed_session(request, deps.open_db, deps.settings, deps.now))
        if isinstance(user, JSONResponse):
            return user
        address = limit_key(client_address(request, deps.settings))
        refused = _unless_busy(
            lambda: change_password(
                deps,
                UUID(user.id),
                current=body.current_password,
                new=body.new_password,
                address=address,
            )
        )
        if refused is not None:
            return problem(refused.code, retry_after=refused.retry_after)
        response = Response(status_code=204)
        clear_auth_cookies(response, deps.settings)
        return finish(response)


def add_auth_routes(
    app: FastAPI,
    settings: Settings,
    open_db: Opener,
    throttle: LoginThrottle,
    now: Clock,
) -> None:
    """Register the session routes."""
    deps = SignInDeps(settings, throttle, now, open_db)
    _add_health(app)
    _add_login(app, deps)
    _add_logout(app, settings, open_db, now)
    _add_me(app, settings, open_db, now)
    _add_locale(app, settings, open_db, now)
    _add_password(app, deps)
