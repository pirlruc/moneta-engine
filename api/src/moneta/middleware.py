"""The HTTP edge: security headers, errors without details, and a limit on request bodies.

Each class is plain ASGI. A request passes them in the order headers, errors, body limit, and
then reaches the routes.
"""

from types import TracebackType

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from moneta.errors import problem
from moneta.logging import log
from moneta_ingest.sniff import MAX_UPLOAD_BYTES

MAX_BODY_BYTES = 1024 * 1024
# The multipart framing and the account field travel with the file.
_OVERRIDES = {
    ("POST", "/api/v1/imports"): MAX_UPLOAD_BYTES + 65_536,
    ("POST", "/api/v1/rules:import"): 4 * 1024 * 1024,
}
_ALWAYS = {
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
    "cross-origin-resource-policy": "same-origin",
}
# No includeSubDomains: the host may share a domain with other applications.
_TRANSPORT = ("strict-transport-security", "max-age=31536000")


class SecurityHeaders:
    """Add the security headers to every response that does not set them itself.

    Args:
        app: The application inside.
        secure: Whether clients reach the service over TLS.
    """

    def __init__(self, app: ASGIApp, *, secure: bool) -> None:
        self.app = app
        self.headers = dict(_ALWAYS)
        if secure:
            self.headers[_TRANSPORT[0]] = _TRANSPORT[1]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on and complete the response headers."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def stamp(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self.headers.items():
                    headers.setdefault(name, value)
            await send(message)

        await self.app(scope, receive, stamp)


class Unhandled:
    """Answer an unexpected error with a problem that says nothing about it.

    Args:
        app: The application inside.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Run the request inside the error boundary."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        async with _Boundary(scope, receive, send) as boundary:
            await self.app(scope, receive, boundary.send)


class _Boundary:
    """One request. An error stops here, so no server prints its message and traceback.

    Args:
        scope: The request. The router adds the matched route to it.
        receive: The request channel.
        send: The response channel.
    """

    def __init__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.scope = scope
        self.receive = receive
        self.outer = send
        self.started = False

    async def send(self, message: Message) -> None:
        """Forward a message and remember that the answer has begun."""
        if message["type"] == "http.response.start":
            self.started = True
        await self.outer(message)

    async def __aenter__(self) -> "_Boundary":
        """Open the boundary.

        Returns:
            This request.
        """
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> bool:
        """Log the type of an error and answer 500. A client that left is not an error.

        A cancellation or a shutdown passes through. When the answer has begun, the server
        closes the connection, which the client sees as a cut response.

        Returns:
            True when the error ends here.
        """
        if not isinstance(error, Exception):
            return False
        if isinstance(error, ClientDisconnect):
            return True
        # The route template, never the path: a path can hold an id or a name.
        route = getattr(self.scope.get("route"), "path", "unmatched")
        log("unhandled_error", type=type(error).__name__, route=route)
        if not self.started:
            answer = problem(500, "internal_error", "The request failed.")
            await answer(self.scope, self.receive, self.outer)
        return True


class BodyLimit:
    """Refuse a request body over its cap, declared or counted.

    Args:
        app: The application inside.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Apply the cap of this method and path."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cap = _OVERRIDES.get((scope["method"], scope["path"]), MAX_BODY_BYTES)
        counted = _Counted(cap, scope, receive, send)
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > cap:
            await counted.refuse()
            return
        try:
            await self.app(scope, counted.receive, counted.send)
        except Exception:
            # Past the cap, the application was told the client left, so what it raised then is
            # our doing and the 413 already went out.
            if counted.left < 0:
                return
            raise


class _Counted:
    """One request body, counted as it arrives.

    Args:
        cap: The largest body accepted.
        scope: The request.
        receive: The request channel.
        send: The response channel.
    """

    def __init__(self, cap: int, scope: Scope, receive: Receive, send: Send) -> None:
        self.left = cap
        self.scope = scope
        self.inner = receive
        self.outer = send
        self.started = False
        self.refused = False

    async def refuse(self) -> None:
        """Send the 413 and close the connection: the rest of the body is not read."""
        self.refused = True
        answer = problem(413, "body_too_large", "The body is too large.")
        answer.headers["connection"] = "close"
        await answer(self.scope, self.inner, self.outer)

    async def receive(self) -> Message:
        """Return the next message, or a disconnect once the body passes the cap.

        Returns:
            The request message.
        """
        if self.left < 0:
            return {"type": "http.disconnect"}
        message = await self.inner()
        self.left -= len(message.get("body", b""))
        if self.left >= 0:
            return message
        if not self.started:
            await self.refuse()
        return {"type": "http.disconnect"}

    async def send(self, message: Message) -> None:
        """Forward the answer of the application, unless the 413 already went out."""
        if self.refused:
            return
        if message["type"] == "http.response.start":
            self.started = True
        await self.outer(message)
