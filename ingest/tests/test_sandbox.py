"""The parse process hides worker failures and stops a slow parser."""

import pytest

from moneta_ingest import probe_calls
from moneta_ingest.errors import ParseError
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
