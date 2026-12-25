"""Closed failures for synthetic card statements."""

import contextlib

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moneta_ingest.cetelem_pdf import parse_cetelem_pdf
from moneta_ingest.errors import ParseError
from moneta_ingest.synthetic_pdf import (
    blank_statement,
    locked_statement,
    prose_statement,
    statement_replacing,
)

_ANCHORS = [
    ("Cashback", "header", None),
    ("05/01/2024Valor em dívida fecho extrato anterior", "opening", None),
    ("Período extrato atual", "period", None),
    ("Data emissão extrato", "statement_date", None),
    ("Data de pagamento", "due_date", None),
    ("Limite de crédito", "new_balance", None),
]


def test_an_encrypted_statement_is_rejected() -> None:
    """A password-protected file fails before any word is read."""
    error = _parse(locked_statement())
    assert error.code == "encrypted_pdf"
    assert str(error) == "encrypted_pdf"


def test_a_page_with_no_words_has_no_text_layer() -> None:
    """A blank page is not a statement."""
    assert _parse(blank_statement()).code == "no_text_layer"


def test_words_without_the_layout_are_rejected() -> None:
    """Prose fails closed."""
    assert _parse(prose_statement()).code == "layout_unrecognized"


@pytest.mark.parametrize(("text", "column", "row"), _ANCHORS)
def test_each_anchor_is_required(text: str, column: str, row: None) -> None:
    """A file without one of them is not read in part."""
    error = _parse(statement_replacing({text: "outro"}))
    assert (error.code, error.column, error.row) == ("layout_unrecognized", column, row)


def test_the_payment_mode_heading_is_required_for_the_cashback_total() -> None:
    """The total has no label of its own, so its place depends on that heading."""
    headings = ("Modalidade de pagamento", "Modalidade de pagamento: total")
    error = _parse(statement_replacing(dict.fromkeys(headings, "outro")))
    assert (error.code, error.column) == ("layout_unrecognized", "cashback_total")


@pytest.mark.parametrize(
    "changes",
    [
        {"1.344,56": "1.000,00"},
        {"10,00": "0,00", "1.344,56": "1.334,56"},
    ],
)
def test_a_balance_that_gives_no_sign_names_the_row(changes: dict[str, str]) -> None:
    """Neither direction, or both for a zero, is an error and never a guess."""
    error = _parse(statement_replacing(changes))
    assert (error.code, error.row, error.column) == ("balance_mismatch", 2, "balance")


def test_a_printed_debt_that_differs_from_the_last_balance_is_refused() -> None:
    """A table that was read in part cannot pass."""
    error = _parse(statement_replacing({"12/01/2024": "resumo"}))
    assert (error.code, error.column) == ("balance_mismatch", "new_balance")


def test_a_cashback_total_that_differs_from_the_rows_is_refused() -> None:
    """The printed total checks the column."""
    error = _parse(statement_replacing({"37,34": "37,33"}))
    assert (error.code, error.column) == ("bad_amount", "cashback_total")


@pytest.mark.parametrize(
    ("old", "new", "code", "column"),
    [
        ("06/01/2024", "01/01/1999", "bad_date", "booking_date"),
        ("05/02/2024", "99/02/2024", "bad_date", "statement_date"),
        ("1.234,56", "-1.234,56", "bad_amount", "amount"),
        ("37,04", "nope", "bad_amount", "cashback"),
        ("06/01/2024LOJA INVENTADA UM", "06/01/2024", "layout_unrecognized", "description"),
        ("06/01/2024LOJA INVENTADA UM", "LOJA INVENTADA UM", "bad_date", "value_date"),
        ("20/02/2024", "em breve", "layout_unrecognized", "due_date"),
    ],
)
def test_a_bad_cell_names_the_column_and_keeps_its_text_out(
    old: str, new: str, code: str, column: str
) -> None:
    """The message is only the code."""
    error = _parse(statement_replacing({old: new}))
    assert (error.code, error.column) == (code, column)
    assert str(error) == code


@pytest.mark.parametrize(
    ("changes", "code", "column"),
    [
        ({"30,00": "sem"}, "bad_amount", "amount_debited"),
        ({"37,34": "sem"}, "bad_amount", "cashback_total"),
    ],
)
def test_a_printed_figure_that_cannot_be_read_is_refused(
    changes: dict[str, str], code: str, column: str
) -> None:
    """Each figure of the facts is required."""
    error = _parse(statement_replacing(changes))
    assert (error.code, error.column) == (code, column)


@given(st.binary(max_size=64))
def test_random_pdf_bytes_raise_parse_error(payload: bytes) -> None:
    """Bytes that claim to be a PDF either parse or raise a parse code."""
    with contextlib.suppress(ParseError):
        parse_cetelem_pdf(b"%PDF-1.4\n" + payload)


def _parse(data: bytes) -> ParseError:
    """Return the parse error.

    Returns:
        The error.

    Raises:
        AssertionError: Parsing succeeded.
    """
    try:
        parse_cetelem_pdf(data)
    except ParseError as exc:
        return exc
    raise AssertionError("parsed")
