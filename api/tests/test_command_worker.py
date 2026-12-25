"""`worker`, `worker --check`, and the legacy commands."""

from pathlib import Path

import pytest

from command_support import empty_database, fresh_database
from moneta.commands import worker
from moneta.entry import main
from moneta.jobs import health
from moneta.jobs.stop import Interrupted, Stop
from test_parity_report import _bytes

__all__ = ["empty_database", "fresh_database"]


def test_worker_refuses_an_old_schema(empty_database: str) -> None:
    """The worker does not run jobs on a database that is not at head."""
    assert main(("worker",)) == 6
    assert main(("worker", "--fast")) == 2


def test_worker_needs_no_secret(fresh_database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the database URL is read, and a stop during the work is a clean end."""
    monkeypatch.delenv("MONETA_SESSION_SECRET", raising=False)
    stops: list[Stop] = []
    monkeypatch.setattr(worker, "serve", lambda _engine, stop: stops.append(stop))
    assert main(("worker",)) == 0
    assert len(stops) == 1

    def interrupted(_engine: object, _stop: Stop) -> None:
        raise Interrupted

    monkeypatch.setattr(worker, "serve", interrupted)
    assert main(("worker",)) == 0


def test_worker_check_reads_only_the_health_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No database and no secret is needed."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(health, "PATH", tmp_path / "alive")
    assert main(("worker", "--check")) == 1
    health.touch(tmp_path / "alive")
    assert main(("worker", "--check")) == 0
    assert main(("worker", "--check", "now")) == 2


def test_parity_report_needs_only_the_workbook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The report opens no database."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    path = tmp_path / "book.xlsx"
    path.write_bytes(_bytes())
    assert main(("parity-report", str(path))) == 0
    assert main(("parity-report", str(tmp_path / "missing.xlsx"))) == 2


def test_migrate_legacy_uses_the_configured_database(fresh_database: str, tmp_path: Path) -> None:
    """A dry run of a synthetic workbook is stored. A missing file is bad usage."""
    path = tmp_path / "book.xlsx"
    path.write_bytes(_bytes())
    assert main(("migrate-legacy", str(tmp_path / "missing.xlsx"))) == 2
    assert main(("migrate-legacy", str(path))) == 0
