"""Cached column headers and rows that are not months."""

from datetime import date

from moneta.reports.cached import cached_lines
from moneta.reports.kinds import column_code
from moneta_ingest.legacy_grid import Grid


def test_a_short_or_blank_grid_adds_no_column() -> None:
    """A missing month, a short row, or a bad amount is not a column."""
    blank = Grid("g", (("Ano-Mês", "Casa"),))
    short_month = Grid("g", (("Casa", "Ano-Mês"), (10,)))
    bad_amount = Grid("g", (("Ano-Mês", "Casa"), (date(2024, 1, 31), "nope")))
    short_row = Grid("g", (("Ano-Mês", "Casa"), (date(2024, 1, 31),)))
    assert cached_lines((), (blank, short_month, bad_amount, short_row)) == ("cached unknown 0",)


def test_short_and_full_headers_name_one_column() -> None:
    """The pivot may use the short label or the legacy name."""
    assert column_code("Total") == "total"
    assert column_code("Casa") == "casa"
    assert column_code("Despesas Saúde") == "saude"
    assert column_code("Despesas Filho") == "extra"
    assert column_code("Despesas Cartão Crédito") is None
    assert column_code("Notas") is None
