"""Cached month cells are compared with the legacy totals."""

from datetime import UTC, date, datetime
from pathlib import Path

from _pytest.capture import CaptureFixture
from sqlalchemy.orm import Session

from moneta.cli import main
from parity_books import workbook

pytest_plugins = ("legacy_support",)

_NOW = datetime(2026, 6, 1, tzinfo=UTC)


def test_cached_cells_match_the_legacy_total(
    session: Session,
    capsys: CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """A cached month agrees with legacy spending and not with health."""
    path = tmp_path / "book.xlsx"
    path.write_bytes(workbook((date(2024, 1, 31), 10, 2, 10, "nota")))
    assert main(("parity-report", str(path)), session, _NOW) == 0
    text = capsys.readouterr().out
    assert "cached casa compared 1 equal 1 max_diff 0" in text
    assert "cached saude compared 1 equal 0 max_diff 200" in text
    assert "cached total compared 1 equal 1 max_diff 0" in text
    assert "cached unknown 1" in text
    assert "9900" not in text
    assert "Notas" not in text


def test_a_different_cached_amount_is_the_largest_gap(
    session: Session,
    capsys: CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Half a euro of disagreement is reported as fifty minor units."""
    path = tmp_path / "book.xlsx"
    path.write_bytes(workbook((date(2024, 1, 31), 10.5, None, 10, None)))
    assert main(("parity-report", str(path)), session, _NOW) == 0
    text = capsys.readouterr().out
    assert "cached casa compared 1 equal 0 max_diff 50" in text
    assert "cached saude" not in text


def test_a_label_that_is_not_a_month_is_not_compared(
    session: Session,
    capsys: CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Text, an old year, and month 13 do not become cached months."""
    path = tmp_path / "book.xlsx"
    path.write_bytes(workbook(("2024-01", 10, 2, 10, None), bad=True))
    assert main(("parity-report", str(path)), session, _NOW) == 0
    text = capsys.readouterr().out
    assert "cached casa compared 1 equal 1 max_diff 0" in text
