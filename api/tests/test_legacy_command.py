"""`migrate-legacy` prepares a map and can register legacy lines."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from legacy_support import conta_book, ledger_ids, line
from moneta.cli import main
from moneta_ingest.synthetic_legacy import prose_workbook, sample_workbook

pytest_plugins = ("legacy_support",)

_CLOCK = datetime(2024, 6, 1, tzinfo=UTC)


def test_apply_is_refused_without_reading(session: Session) -> None:
    """A leading flag is not a path, so the command does not open it."""
    assert main(("migrate-legacy", "--apply", "missing-workbook"), session, _CLOCK) == 2


def test_a_bad_command_returns_2(session: Session) -> None:
    """A missing path, a bad flag, and another command are refused."""
    assert main(("migrate-legacy",), session, _CLOCK) == 2
    assert main(("migrate-legacy", "--cutoff"), session, _CLOCK) == 2
    assert main((), session, _CLOCK) == 2
    assert main(("other",), session, _CLOCK) == 2


def test_a_missing_or_unreadable_workbook_returns_2(session: Session, tmp_path: Path) -> None:
    """A missing file and a workbook without a legacy table are refused."""
    prose = tmp_path / "prose.xlsx"
    prose.write_bytes(prose_workbook())
    assert main(("migrate-legacy", str(tmp_path / "missing.xlsx")), session, _CLOCK) == 2
    assert main(("migrate-legacy", str(prose)), session, _CLOCK) == 2


def test_the_command_prints_counts_and_anomaly_rows(
    session: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The sample workbook prints counts and row numbers, not cell text."""
    path = tmp_path / "sample.xlsx"
    path.write_bytes(sample_workbook())
    code = main(
        ("migrate-legacy", str(path), "--cutoff", "2024-01-01", "--dry-run"),
        session,
        _CLOCK,
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "held_back 3\n" in out
    assert "table tbConta 3\n" in out
    assert "code tbConta Montante bad_amount 1\n" in out
    assert "anomaly tbConta " in out
    assert "COMPRA" not in out


def test_a_clean_workbook_prints_no_anomaly_row(
    session: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A workbook with no skipped row prints a zero anomaly count."""
    path = tmp_path / "clean.xlsx"
    path.write_bytes(conta_book((line(None),)))
    code = main(("migrate-legacy", str(path), "--dry-run"), session, _CLOCK)
    out = capsys.readouterr().out
    assert code == 0
    assert "anomalies 0\n" in out
    assert "anomaly " not in out
    assert "registered" not in out


def test_an_unknown_category_is_printed_and_stored_nowhere(
    session: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command lists the unknown category and leaves the ledger alone."""
    path = tmp_path / "unknown.xlsx"
    path.write_bytes(conta_book((line("RARO TESTE", category="Despesas Fantasma"),)))
    before = ledger_ids(session)
    code = main(("migrate-legacy", str(path)), session, _CLOCK)
    err = capsys.readouterr().err
    assert code == 4
    assert err == "unknown_category 1\n"
    assert ledger_ids(session) == before
