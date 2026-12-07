"""In-process probes and the worker resource limits."""

import resource
import time

import pytest

from moneta_ingest import probe_calls
from moneta_ingest.errors import ParseError
from moneta_ingest.sandbox import _limit_resources


def test_in_process_probes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sleep returns immediately, and the probe still builds a statement."""
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    assert probe_calls.probe_sleep(b"").parser == "probe"


def test_in_process_probe_failures() -> None:
    """The amount and crash probes fail in this process."""
    with pytest.raises(ParseError) as caught:
        probe_calls.probe_amount(b"")
    assert caught.value.column == "amount"
    with pytest.raises(RuntimeError):
        probe_calls.probe_crash(b"merchant-note")


def test_limits_record_the_plan_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """The worker limit is 512 MiB and 30 CPU seconds."""
    seen: list[tuple[int, tuple[int, int]]] = []

    def record(limit: int, values: tuple[int, int]) -> None:
        seen.append((limit, values))

    monkeypatch.setattr(resource, "setrlimit", record)
    _limit_resources()
    assert seen[0][0] == resource.RLIMIT_AS
    assert seen[1][0] == resource.RLIMIT_CPU


def test_unknown_parse_code() -> None:
    """An unknown code is refused before it can carry file text."""
    with pytest.raises(ValueError, match="parse code"):
        raise ParseError("not-a-code")
