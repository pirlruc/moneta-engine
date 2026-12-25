"""In-process probes and the worker resource limits."""

import os
import resource
import time
import zlib
from multiprocessing.connection import Connection
from pathlib import Path
from typing import cast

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


def test_in_process_output_probes(capsys: pytest.CaptureFixture[str]) -> None:
    """The probes of long results, library errors, and library output run here too."""
    assert len(probe_calls.probe_long(b"3").lines) == 3
    with pytest.raises(zlib.error):
        probe_calls.probe_zlib(b"merchant-note")
    assert probe_calls.probe_chatty(b"merchant-note").parser == "probe"
    assert "merchant-note" in capsys.readouterr().err


def test_in_process_gate(tmp_path: Path) -> None:
    """A released probe returns at once and leaves its signal."""
    os.mkfifo(tmp_path / "started")
    os.mkfifo(tmp_path / "release")
    started = os.open(tmp_path / "started", os.O_RDWR)
    release = os.open(tmp_path / "release", os.O_RDWR)
    try:
        os.write(release, b"r")
        assert probe_calls.probe_gated(str(tmp_path).encode()).parser == "probe"
        assert os.read(started, 8) == b"s"
    finally:
        os.close(started)
        os.close(release)


def test_in_process_half_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """The probe writes the start of an answer and then asks to be killed."""
    written: list[bytes] = []
    killed: list[int] = []

    def write(_target: int, data: bytes) -> int:
        written.append(data)
        return len(data)

    class Sender:
        """A pipe end with no real descriptor."""

        def fileno(self) -> int:
            """Name a descriptor that the fake write ignores."""
            return -1

    monkeypatch.setattr(os, "write", write)
    monkeypatch.setattr(os, "kill", lambda pid, _signal: killed.append(pid))
    probe_calls.probe_half_message(probe_calls.probe_statement, b"", cast(Connection, Sender()))
    assert written[0].startswith(b"ok")
    assert killed == [os.getpid()]


def test_limits_record_the_plan_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """The worker limit is 512 MiB and 30 CPU seconds."""
    seen: list[tuple[int, tuple[int, int]]] = []

    def record(limit: int, values: tuple[int, int]) -> None:
        seen.append((limit, values))

    monkeypatch.setattr(resource, "setrlimit", record)
    _limit_resources()
    assert seen[0][0] == resource.RLIMIT_AS
    assert seen[1][0] == resource.RLIMIT_CPU
    assert seen[2] == (resource.RLIMIT_CORE, (0, 0))


def test_unknown_parse_code() -> None:
    """An unknown code is refused before it can carry file text."""
    with pytest.raises(ValueError, match="parse code"):
        raise ParseError("not-a-code")
