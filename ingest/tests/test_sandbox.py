"""The parse process hides worker failures and stops a slow parser."""

import multiprocessing
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing.context import ForkServerProcess

import pytest

from moneta_ingest import probe_calls
from moneta_ingest.errors import ParseError, SandboxError
from moneta_ingest.registry import register
from moneta_ingest.sandbox import run_parser
from moneta_ingest.sniff import FileKind
from moneta_ingest.upload import read_upload


def test_registered_parser_returns_a_statement() -> None:
    """A recognized file is parsed by the registered callable."""
    register(FileKind.PDF, probe_calls.probe_statement)
    statement = read_upload(b"%PDF-probe")
    assert statement.parser == "probe"
    assert statement.lines[0].description == "Probe"


def test_parser_error_keeps_the_location() -> None:
    """A parser error keeps its code, row, and column name."""
    register(FileKind.CSV, probe_calls.probe_amount)
    with pytest.raises(ParseError) as caught:
        read_upload(b"date,amount\n1,2\n")
    assert caught.value.code == "bad_amount"
    assert caught.value.row == 4
    assert caught.value.column == "amount"


def test_worker_crash_hides_the_bytes() -> None:
    """A worker crash becomes an unrecognized layout and hides the bytes."""
    leaked = "merchant-note"
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_crash, leaked.encode())
    assert caught.value.code == "layout_unrecognized"
    assert leaked not in str(caught.value)


def test_timeout_stops_the_process() -> None:
    """A parser that waits is stopped, and the next parse still runs."""
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_sleep, b"%PDF-", timeout_s=0.2)
    assert caught.value.code == "timeout"
    statement = run_parser(probe_calls.probe_statement, b"%PDF-", timeout_s=10)
    assert statement.institution == "Probe"


def test_unregistered_pdf_is_unrecognized() -> None:
    """A PDF with no registered parser is not a ledger line."""
    with pytest.raises(ParseError) as caught:
        read_upload(b"%PDF-1.7")
    assert caught.value.code == "layout_unrecognized"


@pytest.fixture
def inherited_streams(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start parser processes with `spawn`, so they write to the streams pytest captures.

    A `forkserver` child writes to whatever the server held when it first started.
    """
    spawn = multiprocessing.get_context("spawn")
    monkeypatch.setattr(multiprocessing, "get_context", lambda _method: spawn)


def test_a_long_statement_is_returned() -> None:
    """A result larger than the pipe buffer is read while the parser still writes it."""
    statement = run_parser(probe_calls.probe_long, b"1000", timeout_s=10)
    assert len(statement.lines) == 1000


def test_too_many_lines_are_refused() -> None:
    """A statement of more than 10 000 lines is too large."""
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_long, b"10001", timeout_s=20)
    assert caught.value.code == "too_large"


def test_an_oversized_answer_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The parent stops reading past its byte limit."""
    monkeypatch.setattr("moneta_ingest.sandbox.MAX_RESULT_BYTES", 16)
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_statement, b"", timeout_s=10)
    assert caught.value.code == "too_large"


@pytest.mark.usefixtures("inherited_streams")
def test_a_library_exception_writes_nothing(capfd: pytest.CaptureFixture[str]) -> None:
    """An exception outside the usual families prints no traceback with the bytes."""
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_zlib, b"SYNTHETIC-MERCHANT")
    assert caught.value.code == "layout_unrecognized"
    assert capfd.readouterr() == ("", "")


@pytest.mark.usefixtures("inherited_streams")
def test_library_output_is_discarded(capfd: pytest.CaptureFixture[str]) -> None:
    """A warning or a print from a library does not reach the log of the API."""
    run_parser(probe_calls.probe_chatty, b"SYNTHETIC-MERCHANT")
    assert capfd.readouterr() == ("", "")


def test_a_half_written_answer_fails_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A child killed in the middle of the answer is an end of stream, not a wait."""
    monkeypatch.setattr("moneta_ingest.sandbox._invoke", probe_calls.probe_half_message)
    started = time.monotonic()
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_statement, b"", timeout_s=30)
    assert caught.value.code == "layout_unrecognized"
    assert time.monotonic() - started < 10


def test_parsers_run_from_several_threads() -> None:
    """Concurrent uploads each get their own answer."""
    sizes = [b"1", b"300", b"2", b"700", b"3", b"500"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        found = pool.map(lambda size: run_parser(probe_calls.probe_long, size), sizes)
    assert [len(statement.lines) for statement in found] == [int(size) for size in sizes]


def test_a_process_that_cannot_start_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failure of the machine is not reported as a bad file."""

    def refuse(_process: object) -> None:
        raise OSError("no more processes")

    monkeypatch.setattr(ForkServerProcess, "start", refuse)
    with pytest.raises(SandboxError):
        run_parser(probe_calls.probe_statement, b"")
