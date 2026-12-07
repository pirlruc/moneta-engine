"""The parse pool hides worker failures and stops a slow parser."""

import pytest

import probe_calls
from moneta_ingest.errors import ParseError
from moneta_ingest.registry import register
from moneta_ingest.sandbox import _end, _limit_resources, _replace_pool, _terminate, run_parser
from moneta_ingest.sniff import FileKind
from moneta_ingest.upload import read_upload


def test_registered_parser_returns_a_statement() -> None:
    register(FileKind.PDF, probe_calls.probe_statement)
    statement = read_upload(b"%PDF-probe")
    assert statement.parser == "probe"
    assert statement.lines[0].description == "Probe"


def test_parser_error_keeps_the_location() -> None:
    register(FileKind.CSV, probe_calls.probe_amount)
    with pytest.raises(ParseError) as caught:
        read_upload(b"date,amount\n1,2\n")
    assert caught.value.code == "bad_amount"
    assert caught.value.row == 4
    assert caught.value.column == "amount"


def test_worker_crash_hides_the_bytes() -> None:
    leaked = "merchant-note"
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_crash, leaked.encode())
    assert caught.value.code == "layout_unrecognized"
    assert leaked not in str(caught.value)


def test_timeout_replaces_the_pool() -> None:
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_sleep, b"%PDF-", timeout_s=0.2)
    assert caught.value.code == "timeout"
    statement = run_parser(probe_calls.probe_statement, b"%PDF-", timeout_s=10)
    assert statement.institution == "Probe"


def test_worker_must_return_a_statement() -> None:
    with pytest.raises(ParseError) as caught:
        run_parser(probe_calls.probe_wrong, b"date,amount\n1,2\n")
    assert caught.value.code == "layout_unrecognized"


def test_limits_record_the_plan_values(monkeypatch: pytest.MonkeyPatch) -> None:
    import resource

    seen: list[tuple[int, tuple[int, int]]] = []

    def record(limit: int, values: tuple[int, int]) -> None:
        seen.append((limit, values))

    monkeypatch.setattr(resource, "setrlimit", record)
    _limit_resources()
    assert seen[0][0] == resource.RLIMIT_AS
    assert seen[1][0] == resource.RLIMIT_CPU


def test_stop_ignores_a_missing_process_table() -> None:
    _end(None)
    _terminate(object())
    import moneta_ingest.sandbox as sandbox

    current = sandbox.PARSE_POOL.current
    sandbox.PARSE_POOL.current = None
    _replace_pool()
    sandbox.PARSE_POOL.current = current


def test_unknown_parse_code() -> None:
    with pytest.raises(ValueError, match="parse code"):
        ParseError("not-a-code")


def test_unregistered_pdf_is_unrecognized() -> None:
    with pytest.raises(ParseError) as caught:
        read_upload(b"%PDF-1.7")
    assert caught.value.code == "layout_unrecognized"
