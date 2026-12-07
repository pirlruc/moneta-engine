"""Cell failures for the legacy reader. Every value is synthetic."""

from datetime import date

from moneta_contracts.legacy import LegacyAdjustment, LegacyAnomaly, LegacySpendRow
from moneta_ingest.legacy_rows import (
    adjustment_row,
    cashback_row,
    conta_row,
    read_day,
    read_money,
    spend_row,
)
from moneta_ingest.legacy_workbook import read
from moneta_ingest.synthetic_legacy import scope_edges

_DAY = "02-01-2024"


def test_numbers_dates_and_blank_text_fail_closed() -> None:
    """A bool, an overflow serial, and a blank day are anomalies."""
    assert _code(read_money(True, "conta", 3)) == "bad_amount"
    assert _code(read_money("", "conta", 3)) == "bad_amount"
    assert _code(read_day(1e20, "conta", 3)) == "bad_date"
    assert _code(read_day(True, "conta", 3)) == "bad_date"
    assert _code(read_day("  ", "conta", 3)) == "bad_date"
    assert read_day(date(2024, 1, 2), "conta", 3) == date(2024, 1, 2)
    assert read_day(45293, "conta", 3) == date(2024, 1, 2)


def test_spend_rows_stop_at_the_first_bad_cell() -> None:
    """Cash and card rows report the first bad cell and keep a blank settlement."""
    bad_day = spend_row(
        ("nope", "COMPRA LOJA TESTE", 1, "Casa"),
        3,
        "levantamento",
        with_settlement=False,
    )
    empty = spend_row((_DAY, "", 1, "Casa"), 3, "levantamento", with_settlement=False)
    bad_amount = (_DAY, "COMPRA LOJA TESTE", "nope", "Casa")
    long_category = (_DAY, "COMPRA LOJA TESTE", 1, "A" * 501)
    card = (_DAY, "COMPRA LOJA TESTE", 1, "Casa", "nope")
    blank = (_DAY, "COMPRA LOJA TESTE", 1, None, "  ")
    assert _code(bad_day) == "bad_date"
    assert _code(empty) == "incomplete"
    assert _code(spend_row(bad_amount, 3, "x", with_settlement=False)) == "bad_amount"
    assert _code(spend_row(long_category, 3, "levantamento", with_settlement=False)) == "incomplete"
    assert _code(spend_row(card, 3, "cartao", with_settlement=True)) == "bad_date"
    assert _settlement(spend_row(blank, 3, "cartao", with_settlement=True)) is None


def test_cashback_rows_stop_at_the_first_bad_cell() -> None:
    """Cashback rows report the first bad cell."""
    assert _code(cashback_row(("nope", "COMPRA LOJA TESTE", 1, 1, "Cetelem"), 3)) == "bad_date"
    assert _code(cashback_row((_DAY, "", 1, 1, "Cetelem"), 3)) == "incomplete"
    bad_amount = (_DAY, "COMPRA LOJA TESTE", "nope", 1, "Cetelem")
    bad_cashback = (_DAY, "COMPRA LOJA TESTE", 1, True, "Cetelem")
    assert _code(cashback_row(bad_amount, 3)) == "bad_amount"
    assert _code(cashback_row(bad_cashback, 3)) == "bad_amount"
    assert _code(cashback_row((_DAY, "COMPRA LOJA TESTE", 1, 1, ""), 3)) == "incomplete"


def test_adjustments_stop_at_the_first_bad_cell() -> None:
    """Adjustment rows report the first bad cell and keep a blank date."""
    assert _code(adjustment_row(("", 1, None), 3)) == "incomplete"
    assert _code(adjustment_row(("Ajuste teste", "nope", None), 3)) == "bad_amount"
    assert _code(adjustment_row(("Ajuste teste", 1, "01-01-1999"), 3)) == "bad_date"
    assert _booking(adjustment_row(("Ajuste teste", 1, "  "), 3)) is None


def test_a_later_bank_cell_is_an_anomaly() -> None:
    """A bad description or detail is reported after the dates and the amount."""
    empty = (_DAY, _DAY, "", -1, "Conjunta", "Casa", "Loja")
    long_detail = (_DAY, _DAY, "COMPRA LOJA TESTE", -1, "Conjunta", "Casa", "A" * 501)
    number = (_DAY, _DAY, 1.5, -1, "Conjunta", "Casa", None)
    missing = (_DAY, _DAY, None, -1, "Conjunta", "Casa", "Loja")
    assert _code(conta_row(empty, 3)) == "incomplete"
    assert _code(conta_row(long_detail, 3)) == "incomplete"
    assert _code(conta_row(number, 3)) == "incomplete"
    assert _code(conta_row(missing, 3)) == "incomplete"
    assert _code(read_day({}, "conta", 3)) == "bad_date"


def test_scope_edges_keep_the_first_start_date() -> None:
    """A long label and a bad date are skipped, and a blank ends the list."""
    book = read(scope_edges())
    assert book.scopes == ["Conjunta", "Isolada - A"]
    assert book.start_date == date(2024, 1, 1)
    assert [item.code for item in book.anomalies] == ["incomplete", "bad_date"]
    assert "Depois" not in book.scopes
    assert "A" * 501 not in str(book.anomalies)


def _settlement(value: object) -> date | None:
    """Return a card settlement date.

    Returns:
        The date, or None.

    Raises:
        AssertionError: The value is an anomaly.
    """
    if isinstance(value, LegacySpendRow):
        return value.settlement_date
    raise AssertionError("row")


def _booking(value: object) -> date | None:
    """Return an adjustment date.

    Returns:
        The date, or None.

    Raises:
        AssertionError: The value is an anomaly.
    """
    if isinstance(value, LegacyAdjustment):
        return value.booking_date
    raise AssertionError("row")


def _code(value: object) -> str:
    """Return an anomaly code.

    Returns:
        The code.

    Raises:
        AssertionError: The value is a row.
    """
    if isinstance(value, LegacyAnomaly):
        return value.code
    raise AssertionError("row")
