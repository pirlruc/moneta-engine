"""In-process messages between the parent and a parser worker."""

import multiprocessing
from multiprocessing.queues import Queue

import pytest

from moneta_ingest import probe_calls
from moneta_ingest.errors import ParseError
from moneta_ingest.sandbox import _decode, _failure, _invoke, _run, _take


def test_run_reports_each_outcome() -> None:
    """The in-process runner reports a statement, a parse error, and a crash."""
    queue: Queue[str] = multiprocessing.get_context("forkserver").Queue()
    _run(probe_calls.probe_statement, b"", queue)
    _run(probe_calls.probe_amount, b"", queue)
    _run(probe_calls.probe_crash, b"merchant-note", queue)
    assert queue.get(timeout=1).startswith("ok")
    assert queue.get(timeout=1).startswith("parse")
    assert queue.get(timeout=1) == "crash"


def test_invoke_uses_the_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    """The child entry calls the runner after the resource limit."""
    monkeypatch.setattr("moneta_ingest.sandbox._limit_resources", lambda: None)
    queue: Queue[str] = multiprocessing.get_context("forkserver").Queue()
    _invoke(probe_calls.probe_statement, b"", queue)
    assert queue.get(timeout=1).startswith("ok")


def test_empty_queue_is_unrecognized() -> None:
    """A process that writes nothing is an unrecognized layout."""
    queue: Queue[str] = multiprocessing.get_context("forkserver").Queue()
    with pytest.raises(ParseError) as caught:
        _take(queue)
    assert caught.value.code == "layout_unrecognized"


def test_crash_text_is_unrecognized() -> None:
    """A crash marker does not become a statement."""
    with pytest.raises(ParseError) as caught:
        _decode("crash")
    assert caught.value.code == "layout_unrecognized"


def test_a_blank_location_round_trips() -> None:
    """A parse error may omit the row and the column."""
    with pytest.raises(ParseError) as caught:
        _decode(_failure(ParseError("header_missing")))
    assert caught.value.row is None
    assert caught.value.column is None
