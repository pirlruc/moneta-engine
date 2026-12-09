"""The parity report prints totals and does not register a line."""

from datetime import UTC, date, datetime
from pathlib import Path

from _pytest.capture import CaptureFixture
from sqlalchemy.orm import Session

from moneta.cli import main
from moneta.reports.book import parts_of, personal_scopes, share_bp
from moneta.reports.columns import Slice
from moneta.reports.kinds import classify
from moneta.reports.parity import report_lines
from moneta_contracts.legacy import (
    LegacyContaRow,
    LegacySpendRow,
    LegacyWorkbook,
)
from moneta_ingest.legacy_workbook import conta_titles, levantamento_titles
from moneta_ingest.synthetic_legacy import render

pytest_plugins = ("legacy_support",)

_JAN = date(2024, 1, 1)
_FEB = date(2024, 2, 1)
_NOW = datetime(2026, 6, 1, tzinfo=UTC)


def test_legacy_columns_omit_health() -> None:
    """Health spending changes the corrected total and not the legacy total."""
    lines = report_lines(_parts(), ("Isolada - A",), 1, 5000)
    assert "joint corrected casa 2024-01 1000" in lines
    assert "joint legacy casa 2024-01 1000" in lines
    assert "joint corrected saude 2024-01 200" in lines
    assert "joint legacy saude 2024-01 0" in lines
    assert "joint delta saude 2024-01 200" in lines
    assert "member 1 corrected share 2024-01 600" in lines
    assert "member 1 legacy share 2024-01 500" in lines


def test_a_month_without_legacy_spending_has_no_legacy_share() -> None:
    """Income alone does not invent joint spending, and health has no legacy row."""
    lines = report_lines(_parts(), ("Isolada - A",), 0, 5000)
    assert "member 1 legacy share 2024-02 0" in lines
    assert "member 1 corrected share 2024-03 100" in lines
    assert "member 1 legacy share 2024-03 0" in lines
    assert "unscoped 0" in lines


def test_names_map_onto_columns() -> None:
    """Known expenses stay, settlements drop, and an extra expense is not legacy."""
    casa = classify("Despesas Casa")
    extra = classify("Despesas Filho")
    assert casa is not None
    assert casa.legacy is True
    assert classify("Despesas Cartão Crédito") is None
    assert extra is not None
    assert extra.code == "extra"
    assert extra.legacy is False
    assert classify("Outra") is None


def test_two_adults_split_evenly_and_unscoped_rows_stay_out() -> None:
    """A bank row with no scope is skipped. Cash rows are counted, not added."""
    book = _book()
    parts, unscoped = parts_of(book)
    assert share_bp(tuple(book.scopes)) == 0
    assert share_bp(("Isolada - A", "Isolada - B")) == 5000
    assert personal_scopes(book) == ("Isolada - A",)
    assert unscoped == 1
    assert len(parts) == 2
    assert parts[0].code == "casa"


def test_the_command_prints_totals_without_descriptions(
    tmp_path: Path,
    capsys: CaptureFixture[str],
    session: Session,
) -> None:
    """A readable workbook prints columns. A missing file prints nothing."""
    path = tmp_path / "book.xlsx"
    path.write_bytes(_bytes())
    assert main(("parity-report", str(path)), session, _NOW) == 0
    text = capsys.readouterr().out
    assert "joint corrected casa 2024-01 1000" in text
    assert "COMPRA" not in text
    assert "Isolada" not in text
    assert main(("parity-report",), session, _NOW) == 2
    assert main(("parity-report", "--cutoff"), session, _NOW) == 2
    assert main(("parity-report", str(tmp_path / "missing.xlsx")), session, _NOW) == 2


def _parts() -> tuple[Slice, ...]:
    """Return one joint split, February income, and a health-only March.

    Returns:
        The facts.
    """
    return (
        Slice(_JAN, "joint", "expense", "casa", "fixed", True, -1000),
        Slice(_JAN, "joint", "expense", "saude", "fixed", False, -200),
        Slice(_JAN, "Isolada - A", "income", "receitas", "none", False, 500),
        Slice(_FEB, "Isolada - A", "income", "receitas", "none", False, 100),
        Slice(date(2024, 3, 1), "joint", "expense", "saude", "fixed", False, -200),
    )


def _book() -> LegacyWorkbook:
    """Return one joint expense, one settlement, and one cash row.

    Returns:
        The workbook.
    """
    return LegacyWorkbook(
        conta=[
            _bank("Conjunta", "Despesas Casa", -1000),
            _bank("Conjunta", "Despesas Cartão Crédito", -50),
            _bank("Ambito teste", "Despesas Casa", -10),
            _bank("Isolada - A", "Receitas", 500),
        ],
        levantamento=[_cash()],
        cartao=[],
        cashback=[],
        adjustments=[],
        scopes=["Conjunta"],
        anomalies=[],
    )


def _bank(scope: str, category: str, amount: int) -> LegacyContaRow:
    """Return one bank row.

    Returns:
        The row.
    """
    return LegacyContaRow(
        description="COMPRA LOJA TESTE",
        scope=scope,
        category=category,
        booking_date=_JAN,
        value_date=_JAN,
        amount_minor=amount,
        row_no=1,
    )


def _cash() -> LegacySpendRow:
    """Return one cash row.

    Returns:
        The row.
    """
    return LegacySpendRow(
        row_no=1,
        booking_date=_JAN,
        description="COMPRA LOJA TESTE",
        amount_minor=-100,
        category="Despesas Casa",
    )


def _bytes() -> bytes:
    """Return a workbook with one joint expense and one cash row.

    Returns:
        The xlsx bytes.
    """
    bank = ("02-01-2024", "02-01-2024", "COMPRA LOJA TESTE", -10, "Conjunta", "Despesas Casa", None)
    cash = ("05-01-2024", "COMPRA LOJA TESTE", 1, "Despesas Casa")
    sheets = (
        ("Conta", conta_titles(), (bank,)),
        ("Levantamento", levantamento_titles(), (cash,)),
    )
    return render(sheets)
