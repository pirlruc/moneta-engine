"""A text cell of the export never starts a formula. Amounts and dates stay numbers."""

import csv
import io
import time

import pytest

from moneta.reports.export_csv import _cells, _line

# The place of each text column in a database row, and its place in the CSV record.
_DESCRIPTION = 3
_DANGEROUS = [
    "=1+1",
    "  =1",
    '"=1',
    "' =1",
    "+351 912 000 000",
    "-30",
    "- LOJA",
    "@x",
    "\tLOJA",
    "\rLOJA",
    "\nLOJA",
    "\n=1",
    "\t \r\n=1",
    "\u00a0=1",
    "\uff1d1+1",
    "\uff0b1",
    "\uff0d1",
    "\uff20x",
]
_HARMLESS = [
    "",
    "   ",
    "COMPRA - LOJA",
    "COMPRA LOJA CASA",
    "a=b",
    "x - y",
    "ana.silva@example.com",
    "TEL +351 912 000 000",
    "LOJA, LISBOA",
    "O'BRIEN",
    'BAR "O CANTO"',
    "linha um\nlinha dois",
    "12,50 EUR",
]
_DIALECTS = [(",", "."), (";", ",")]


def _record(text: str, delimiter: str, decimal: str) -> list[str]:
    """Write one row as the export does and read it back with the `csv` module.

    Returns:
        The cells.
    """
    row: tuple[object, ...] = (
        "2099-10-02",
        "2099-10-02",
        "Conta",
        text,
        "LOJA",
        -3000,
        "EUR",
        {},
        {},
        {},
        "",
        1,
    )
    written = _line(_cells(row, {}, "en", decimal), delimiter) + "\r\n"
    records = list(csv.reader(io.StringIO(written, newline=""), delimiter=delimiter))
    assert len(records) == 1
    return records[0]


@pytest.mark.parametrize(("delimiter", "decimal"), _DIALECTS)
@pytest.mark.parametrize("text", _DANGEROUS)
def test_a_formula_start_becomes_text(text: str, delimiter: str, decimal: str) -> None:
    """The cell starts with an apostrophe and keeps the rest."""
    cell = _record(text, delimiter, decimal)[_DESCRIPTION]
    assert cell.startswith("'")
    assert cell.replace("'", "") == text.replace("'", "")


@pytest.mark.parametrize(("delimiter", "decimal"), _DIALECTS)
@pytest.mark.parametrize("text", _HARMLESS)
def test_normal_text_is_unchanged(text: str, delimiter: str, decimal: str) -> None:
    """A description that is no formula is written as stored."""
    assert _record(text, delimiter, decimal)[_DESCRIPTION] == text


@pytest.mark.parametrize(("delimiter", "decimal"), _DIALECTS)
def test_amounts_and_dates_stay_numbers(delimiter: str, decimal: str) -> None:
    """A negative amount is not text."""
    cells = _record("LOJA", delimiter, decimal)
    assert cells[0] == "2099-10-02"
    assert cells[5] == f"-30{decimal}00"


@pytest.mark.parametrize("other", [";", ",", "\t", "\r", "\n"])
@pytest.mark.parametrize(("delimiter", "decimal"), _DIALECTS)
def test_another_delimiter_does_not_split_into_a_formula(
    other: str, delimiter: str, decimal: str
) -> None:
    """A spreadsheet that splits on another character finds no formula cell."""
    cell = _record(f"X{other} =1+1", delimiter, decimal)[_DESCRIPTION]
    assert cell == f"X{other}' =1+1"


@pytest.mark.parametrize("filler", [" ", "\t", "\n", '"', "' ", "\r\n "])
def test_a_long_cell_is_fast(filler: str) -> None:
    """The check takes linear time, also on a run of separators."""
    text = filler * (100_000 // len(filler))
    started = time.perf_counter()
    _record(text, ",", ".")
    assert time.perf_counter() - started < 1
