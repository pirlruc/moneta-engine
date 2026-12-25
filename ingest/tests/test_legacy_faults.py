"""A present sheet that cannot be read is refused with a code, a sheet, and a column."""

import pytest

from moneta_ingest.errors import ParseError
from moneta_ingest.legacy_workbook import read, survey
from moneta_ingest.synthetic_legacy import (
    Sheet,
    bank_row,
    bank_sheet,
    cashback_sheet,
    joint_sheet,
    render,
)


@pytest.mark.parametrize(
    ("sheets", "code", "column"),
    [
        ((bank_sheet(()),), "no_rows", "tbConta."),
        ((bank_sheet((bank_row("nope"),)),), "no_rows", "tbConta."),
        (
            (("Detalhe Conta", ("Data Movimento", "Outra"), ()),),
            "layout_unrecognized",
            "Data Valor",
        ),
        ((("Cashback", ("Cetelem",), ()),), "layout_unrecognized", "Cashback.Cetelem.Data"),
        ((cashback_sheet(),), "no_rows", "Cetelem."),
        ((joint_sheet("muito"),), "no_rows", "Conjunta."),
    ],
)
def test_a_present_sheet_without_rows_is_an_error(
    sheets: tuple[Sheet, ...], code: str, column: str
) -> None:
    """A known sheet never gives a silent empty result."""
    assert survey(render(sheets)).faults[0].code == code
    with pytest.raises(ParseError) as caught:
        read(render(sheets))
    assert caught.value.code == "layout_unrecognized"
    assert column in str(caught.value.column)


def test_a_bad_cashback_row_is_counted() -> None:
    """A bad date in one block names the block and the column."""
    good = ("08-01-2024", "COMPRA UM", 10, 0.3)
    sheet = cashback_sheet(
        (good, ("nope", "COMPRA DOIS", 10, 0.3)), (good,), (("08-01-2024", "UM", 9, 10, 0.1),)
    )
    anomalies = read(render((sheet,))).anomalies
    assert ("bad_date", "Cetelem.Data") in [(item.code, item.column) for item in anomalies]


def test_a_scope_sheet_without_its_header_is_noted() -> None:
    """The start date is then unknown, and one anomaly says so."""
    other = ("Ajuda", ("Outra",), (("x",),))
    book = read(render((other, bank_sheet((bank_row(),)))))
    assert book.start_date is None
    assert [(item.table, item.code) for item in book.anomalies] == [("Ajuda", "unread")]


def test_a_renamed_sheet_is_found_by_its_header() -> None:
    """The header words identify a table when its sheet has another name."""
    _name, titles, rows = bank_sheet((bank_row(),))
    renamed = ("Outra", titles, rows)
    assert len(read(render((renamed,))).conta) == 1


def test_a_programme_out_of_place_is_refused() -> None:
    """The programme names on the first row fix where each block is."""
    book = survey(render((("Cashback", ("Outro",), ()), bank_sheet((bank_row(),)))))
    assert [(item.code, item.column) for item in book.faults] == [
        ("layout_unrecognized", "Cetelem")
    ]
