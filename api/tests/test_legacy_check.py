"""`legacy-check` prints counts and parity, and no text or amount of the workbook."""

from pathlib import Path

import pytest

from moneta.entry import main
from moneta_ingest.synthetic_legacy import (
    Sheet,
    bank_row,
    bank_sheet,
    card_row,
    card_sheet,
    cash_row,
    cash_sheet,
    joint_sheet,
    render,
)

pytest_plugins = ("legacy_support",)

_MEMBER = "Isolada - Fixturea"


def _ledger(*sheets: Sheet) -> bytes:
    """Return a month of joint, personal, and child spending, and one income.

    Returns:
        The xlsx bytes.
    """
    bank = (
        bank_row(amount=-30.01),
        bank_row(amount=-5, category="Despesas Saúde"),
        bank_row(amount=-7, category="Despesas Fixturec"),
        bank_row(amount=100, scope=_MEMBER, category="Receitas"),
        bank_row(amount=-2, scope=_MEMBER),
    )
    cash = (cash_row(amount=10), cash_row("Cetelem - COMPRA LOJA TESTE", 1))
    return render((bank_sheet(bank), cash_sheet(cash), *sheets))


def _with_cached(joint_total: float) -> bytes:
    """Add the cached month columns of the settlement and member sheets.

    Returns:
        The xlsx bytes. Joint casa is 41.01, the other category 7.00.
    """
    name, title, labelled = joint_sheet()
    month = (
        (None, None, "Ano-Mês", None, "one", "two", *(None,) * 13, "outside"),
        (None, None, "2024-01", None, 41.01, joint_total, *(None,) * 13, 5),
    )
    header = ("Ano", "Ano-Mês", "Recebido X", "Parte", "zeros")
    member = ("Fixturea", header, ((2024, "2024-01", 100, -24.005, 0),))
    return _ledger((name, title, (*labelled, *month)), member)


def _run(tmp_path: Path, data: bytes, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    """Run the command without a database.

    Returns:
        The exit status and the output.
    """
    path = tmp_path / "book.xlsx"
    path.write_bytes(data)
    code = main(("legacy-check", str(path)))
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_columns_are_matched_by_value(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A column equal to a recomputed figure is named, without any header word."""
    code, out = _run(tmp_path, _with_cached(48.01), capsys)
    found = [line for line in out.splitlines() if line.startswith("parity ")]
    assert found == [
        "parity Conjunta E joint.casa months 1 equal 1",
        "parity Conjunta F joint.total months 1 equal 1",
        "parity member C m1.received months 1 equal 1",
        "parity member D m1.share.total months 1 equal 1",
        "parity member E zero months 1 equal 1",
    ]
    assert "totals_match yes\n" in out
    assert "unknown_category 1\n" in out
    assert code == 4


def test_the_old_personal_total_leaves_out_health_and_children(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """That sheet has no column for them, so its total and difference omit them."""
    bank = (
        bank_row(amount=-2, scope=_MEMBER),
        bank_row(amount=-3, scope=_MEMBER, category="Despesas Saúde"),
        bank_row(amount=-4, scope=_MEMBER, category="Despesas Fixturec"),
        bank_row(amount=100, scope=_MEMBER, category="Receitas"),
        bank_row(amount=-10),
    )
    header = ("Ano", "Ano-Mês", "Recebido X", "Gasto", "Saldo")
    member = ("Fixturea", header, ((2024, "2024-01", 100, -7, 93),))
    _code, out = _run(tmp_path, render((bank_sheet(bank), member)), capsys)
    assert "parity member D m1.expenses_old.total months 1 equal 1\n" in out
    assert "parity member E m1.difference_old.total months 1 equal 1\n" in out


def test_a_card_line_counts_in_the_month_of_its_value_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The closed-card sheet places a line by that date and not by the purchase."""
    card = card_sheet((card_row(41, value="03-02-2024"),))
    name, title, _rows = joint_sheet()
    months = (
        (None, None, "Ano-Mês", "casa"),
        (None, None, "2024-01", 10),
        (None, None, "2024-02", 41),
    )
    sheets = (bank_sheet((bank_row(amount=-10),)), card, (name, title, months))
    _code, out = _run(tmp_path, render(sheets), capsys)
    assert "parity Conjunta D joint.casa months 2 equal 2\n" in out


def test_a_wrong_total_does_not_match(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A column that equals nothing is reported as none."""
    _code, out = _run(tmp_path, _with_cached(1234.56), capsys)
    assert "parity Conjunta F none months 1 equal 0\n" in out
    assert "totals_match no\n" in out


def test_no_text_or_amount_is_printed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Only layout names, codes, and counts appear."""
    _code, out = _run(tmp_path, _with_cached(48.01), capsys)
    for text in ("COMPRA", "Fixture", "Isolada", "41", "48.", "3000", "Parte", "outside"):
        assert text not in out
    assert "lines tbConta 3\n" in out
    assert "lines tbConta.split 1\n" in out
    assert "route Cetelem 1\n" in out


def test_the_member_and_joint_sheets_are_expected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without their month headers there is no match."""
    code, out = _run(tmp_path, render((bank_sheet((bank_row(),)),)), capsys)
    assert "parity Conjunta no_month_header\n" in out
    assert "parity member no_month_header\n" in out
    assert "totals_match no\n" in out
    assert code == 0


def test_a_sheet_that_cannot_be_read_is_listed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every fault is printed with its sheet and column, and the run is refused."""
    data = render((bank_sheet(()), ("Detalhe Levantamentos", ("Data de Movimento",), ())))
    code, out = _run(tmp_path, data, capsys)
    assert "error tbConta  no_rows\n" in out
    assert "error tbLevantamento Descritivo layout_unrecognized\n" in out
    assert code == 4


def test_a_bad_command_or_file_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A missing file and a workbook without a table return 2."""
    assert main(("legacy-check",)) == 2
    assert main(("legacy-check", str(tmp_path / "missing.xlsx"))) == 2
    code, out = _run(tmp_path, render(()), capsys)
    assert code == 2
    assert "layout_unrecognized" in out
