"""The messages between the parent and a parser process, with both ends in this process."""

import multiprocessing
import os
from collections.abc import Callable
from multiprocessing.process import BaseProcess
from typing import cast

import pytest

from moneta_ingest import probe_calls
from moneta_ingest.errors import ParseError
from moneta_ingest.registry import Parser
from moneta_ingest.sandbox import _decode, _failure, _invoke, _mute, _reap


def _answer(parser: Parser, data: bytes) -> bytes:
    """Run the child entry here and read what it sent.

    Returns:
        Every byte up to the end of the stream.
    """
    receiver, sender = multiprocessing.get_context("forkserver").Pipe(duplex=False)
    with receiver:
        _invoke(parser, data, sender)
        return os.read(receiver.fileno(), 65536)


@pytest.fixture
def unlimited(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the limits and the silence of the child out of the test process."""
    monkeypatch.setattr("moneta_ingest.sandbox._limit_resources", lambda: None)
    monkeypatch.setattr("moneta_ingest.sandbox._mute", lambda: None)


@pytest.mark.usefixtures("unlimited")
def test_the_child_reports_each_outcome() -> None:
    """A statement and a parse error are complete answers."""
    assert _decode(_answer(probe_calls.probe_statement, b"")).parser == "probe"
    with pytest.raises(ParseError) as caught:
        _decode(_answer(probe_calls.probe_amount, b""))
    assert caught.value.code == "bad_amount"
    assert caught.value.row == 4


@pytest.mark.usefixtures("unlimited")
def test_a_crash_leaves_no_message() -> None:
    """An unexpected exception ends the child without the bytes."""
    with pytest.raises(SystemExit) as caught:
        _answer(probe_calls.probe_crash, b"merchant-note")
    assert caught.value.__suppress_context__
    assert "merchant-note" not in str(caught.value)


@pytest.mark.parametrize("message", [b"", b'ok\n{"parser"', b"parse\n", b"other\0"])
def test_an_absent_or_cut_answer_is_unrecognized(message: bytes) -> None:
    """Only an answer with its end mark is read."""
    with pytest.raises(ParseError) as caught:
        _decode(message)
    assert caught.value.code == "layout_unrecognized"


def test_a_blank_location_round_trips() -> None:
    """A parse error may omit the row and the column."""
    with pytest.raises(ParseError) as caught:
        _decode(_failure(ParseError("header_missing")).encode() + b"\0")
    assert caught.value.row is None
    assert caught.value.column is None


def test_the_child_output_goes_nowhere(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both standard streams are pointed at the null device."""
    seen: list[int] = []

    def record(_source: int, target: int) -> None:
        seen.append(target)

    monkeypatch.setattr(os, "dup2", record)
    _mute()
    assert seen == [1, 2]


class _Stubborn:
    """A child that stays alive for a number of checks."""

    def __init__(self, checks: int) -> None:
        self.checks = checks
        self.calls: list[str] = []
        self.join: Callable[[float], None] = lambda _wait: None

    def is_alive(self) -> bool:
        """Count one check down."""
        self.checks -= 1
        return self.checks >= 0

    def terminate(self) -> None:
        """Record a request to stop."""
        self.calls.append("terminate")

    def kill(self) -> None:
        """Record a forced stop."""
        self.calls.append("kill")

    def close(self) -> None:
        """Record the release."""
        self.calls.append("close")


@pytest.mark.parametrize(
    ("checks", "calls"),
    [
        (0, ["close"]),
        (1, ["terminate", "close"]),
        (2, ["terminate", "kill", "close"]),
        (3, ["terminate", "kill"]),
    ],
)
def test_a_child_is_ended_by_force(checks: int, calls: list[str]) -> None:
    """Terminate, then kill. A child that survives both is left open and logged."""
    child = _Stubborn(checks)
    _reap(cast(BaseProcess, child))
    assert child.calls == calls
