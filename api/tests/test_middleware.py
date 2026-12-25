"""The edge classes on their own: the cases a test client cannot send."""

from collections.abc import Callable
from functools import partial

import anyio
import pytest
from pydantic import BaseModel, TypeAdapter
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from moneta.logging import log
from moneta.middleware import BodyLimit, SecurityHeaders, Unhandled

_MEGABYTE = 1024 * 1024
_LINE = TypeAdapter(dict[str, str])


class _Read(BaseModel):
    """The parts of an ASGI message that a check reads."""

    type: str
    status: int = 0
    body: bytes = b""
    more_body: bool = False
    headers: list[tuple[bytes, bytes]] = []


def _run(app: ASGIApp, chunks: list[bytes], path: str = "/x", kind: str = "http") -> list[Message]:
    """Send one request made of body chunks.

    Returns:
        The messages the application sent.
    """
    scope: Scope = {"type": kind, "method": "POST", "path": path, "headers": []}
    queued: list[Message] = [
        {"type": "http.request", "body": chunk, "more_body": True} for chunk in chunks
    ]
    queued.append({"type": "http.request", "body": b"", "more_body": False})
    sent: list[Message] = []

    async def receive() -> Message:
        return queued.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    anyio.run(app, scope, receive, send)
    return sent


async def _drain(receive: Receive) -> int:
    """Read the body to its end.

    Returns:
        The number of bytes.

    Raises:
        ClientDisconnect: The server says the client left.
    """
    size = 0
    while True:
        message = _Read.model_validate(await receive())
        if message.type == "http.disconnect":
            raise ClientDisconnect
        size += len(message.body)
        if not message.more_body:
            return size


async def _reader(_scope: Scope, receive: Receive, send: Send) -> None:
    """Read the body, then answer."""
    await _drain(receive)
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


async def _early(_scope: Scope, receive: Receive, send: Send) -> None:
    """Start the answer before the body is read."""
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await _drain(receive)


async def _stubborn(_scope: Scope, receive: Receive, send: Send) -> None:
    """Keep reading after the disconnect, then answer anyway."""
    while _Read.model_validate(await receive()).type != "http.disconnect":
        pass
    assert _Read.model_validate(await receive()).type == "http.disconnect"
    await send({"type": "http.response.start", "status": 400, "headers": []})


async def _broken(_scope: Scope, _receive: Receive, _send: Send) -> None:
    """Fail without reading."""
    raise KeyError("SECRET")


def _statuses(sent: list[Message]) -> list[int]:
    read = [_Read.model_validate(item) for item in sent]
    return [item.status for item in read if item.type == "http.response.start"]


@pytest.mark.parametrize("app", [_reader, _stubborn])
def test_one_refusal_is_the_whole_answer(app: ASGIApp) -> None:
    """Past the cap the 413 goes out once, and what the application does later is dropped."""
    sent = _run(Unhandled(BodyLimit(app)), [b"x" * _MEGABYTE, b"x"])
    assert _statuses(sent) == [413]
    assert (b"connection", b"close") in _Read.model_validate(sent[0]).headers
    assert len(sent) == 2


def test_a_body_at_the_cap_is_read() -> None:
    """The cap itself is accepted."""
    assert _statuses(_run(BodyLimit(_reader), [b"x" * _MEGABYTE])) == [200]


@pytest.mark.parametrize(("path", "cap"), [("/api/v1/rules:import", 4), ("/api/v1/imports", 10)])
def test_two_routes_take_larger_bodies(path: str, cap: int) -> None:
    """A rule file and a statement file have their own caps."""
    assert _statuses(_run(BodyLimit(_reader), [b"x" * cap * _MEGABYTE], path)) == [200]
    over = [b"x" * cap * _MEGABYTE, b"x" * 65_537]
    assert _statuses(_run(BodyLimit(_reader), over, path)) == [413]


def test_a_started_answer_is_not_replaced() -> None:
    """An answer already on its way gets no second status, and the body stops being read."""
    sent = _run(Unhandled(BodyLimit(_early)), [b"x" * _MEGABYTE, b"x"])
    assert _statuses(sent) == [200]


def test_an_error_below_the_cap_is_not_swallowed() -> None:
    """Only what follows a refusal is ignored."""
    with pytest.raises(KeyError):
        _run(BodyLimit(_broken), [b"x"])


def test_an_error_after_the_answer_began_sends_no_second_status(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The error is logged and the response is left cut."""

    async def half(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("SECRET")

    assert _statuses(_run(Unhandled(half), [])) == [200]
    assert "SECRET" not in capsys.readouterr().err


def test_a_client_that_left_is_not_logged(capsys: pytest.CaptureFixture[str]) -> None:
    """A disconnect during the body is no error and gets no answer."""

    async def left(_scope: Scope, _receive: Receive, _send: Send) -> None:
        raise ClientDisconnect

    assert not _run(Unhandled(left), [])
    assert capsys.readouterr().err == ""


def test_an_error_outside_a_route_names_no_path(capsys: pytest.CaptureFixture[str]) -> None:
    """With no matched route, the log has the type only."""
    assert _statuses(_run(Unhandled(_broken), [], "/private")) == [500]
    line = _LINE.validate_json(capsys.readouterr().err)
    assert line == {"event": "unhandled_error", "type": "KeyError", "route": "unmatched"}


@pytest.mark.parametrize("wrap", [Unhandled, BodyLimit, partial(SecurityHeaders, secure=True)])
def test_other_scopes_pass_through(wrap: Callable[[ASGIApp], ASGIApp]) -> None:
    """A lifespan message reaches the application untouched."""
    seen: list[str] = []

    async def note(scope: Scope, _receive: Receive, _send: Send) -> None:
        seen.append(_Read.model_validate(scope).type)

    _run(wrap(note), [], kind="lifespan")
    assert seen == ["lifespan"]


def test_a_field_that_is_not_listed_stays_out(capsys: pytest.CaptureFixture[str]) -> None:
    """The log takes named fields only."""
    log("event", type="T", message="SECRET")
    assert _LINE.validate_json(capsys.readouterr().err) == {"event": "event", "type": "T"}
