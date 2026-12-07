"""In-process probes and the worker resource limits."""

import time

import pytest

from moneta_ingest import probe_calls
from moneta_ingest.errors import ParseError
from moneta_ingest.sandbox import _end, _limit_resources, _replace_pool, _terminate
from moneta_ingest.upload import read_upload


def test_in_process_probes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    assert probe_calls.probe_sleep(b"").parser == "probe"
    value: object = probe_calls.probe_wrong(b"")
    assert value == "nope"


def test_in_process_probe_failures() -> None:
    with pytest.raises(ParseError) as caught:
        probe_calls.probe_amount(b"")
    assert caught.value.column == "amount"
    with pytest.raises(RuntimeError):
        probe_calls.probe_crash(b"merchant-note")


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
    import moneta_ingest.sandbox as sandbox

    _end(None)
    _terminate(object())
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
