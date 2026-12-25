"""The cashback sheet: three programmes, each with its own way to write a reward."""

import pytest

from moneta_ingest.legacy_workbook import read
from moneta_ingest.synthetic_legacy import cashback_sheet, render

_CETELEM = (("08-01-2024", "COMPRA UM", -10, 0.3),)
_CURVE = (("08-01-2024", "COMPRA UM", 0.1, "X"),)
_PLUTUS = (("08-01-2024", "COMPRA UM", -10, 0.1, 0.03, 3),)


def test_the_cashback_blocks_stand_side_by_side() -> None:
    """Each programme has its own columns, and the summary block is one note."""
    sheet = cashback_sheet(
        (("08-01-2024", "COMPRA UM", -10, 0.3), ("09-01-2024", "COMPRA DOIS", -10, 0.12345)),
        (("08-01-2024", "COMPRA UM", 0.1, "X"), ("09-01-2024", "GASTO", -5, None)),
        (("08-01-2024", "COMPRA UM", -10.5, 0.0713, 0.03, 4.42),),
    )
    book = read(render((sheet,)))
    found = [(row.programme, row.amount_minor, row.cashback_minor) for row in book.cashback]
    assert found == [
        ("Cetelem", 1000, 30),
        ("Cetelem", 1000, 12),
        ("Curve", 0, 10),
        ("Plutus", 1050, 32),
    ]
    assert [(item.table, item.code) for item in book.anomalies] == [
        ("Cashback", "not_cashback"),
        ("Cashback.Pluton", "not_imported"),
    ]
    assert [item.code for item in book.notes] == ["rounded_cashback"]


@pytest.mark.parametrize("rate", [1.5, -0.1, "X", None])
def test_a_plutus_rate_is_between_zero_and_one(rate: object) -> None:
    """The column holds a rate there, and never euros."""
    good = ("08-01-2024", "COMPRA UM", -10, 0.1, 1, 100)
    bad = ("09-01-2024", "COMPRA DOIS", -10, 0.1, rate, 100)
    book = read(render((cashback_sheet(_CETELEM, _CURVE, (good, bad)),)))
    assert [row.cashback_minor for row in book.cashback if row.programme == "Plutus"] == [1000]
    assert ("bad_amount", "Plutus.Cashback") in [(a.code, a.column) for a in book.anomalies]


def test_cashback_in_euros_may_be_empty_or_text() -> None:
    """An empty cell is zero and is noted."""
    rows = (("08-01-2024", "UM", -10, None), ("08-01-2024", "DOIS", -10, "0,10 €"))
    book = read(render((cashback_sheet(rows, _CURVE, _PLUTUS),)))
    assert [row.cashback_minor for row in book.cashback[:2]] == [0, 10]
    assert [item.code for item in book.notes] == ["empty_cashback"]
