"""Closed failures for synthetic card statements."""

import contextlib

from hypothesis import given
from hypothesis import strategies as st

from moneta_ingest.cetelem_pdf import parse_cetelem_pdf
from moneta_ingest.errors import ParseError
from moneta_ingest.synthetic_pdf import (
    blank_statement,
    locked_statement,
    prose_statement,
    statement_replacing,
    statement_without,
)


def test_an_encrypted_statement_is_rejected() -> None:
    """A password-protected file fails before any word is read."""
    error = _parse(locked_statement())
    assert error.code == "encrypted_pdf"
    assert str(error) == "encrypted_pdf"


def test_a_page_with_no_words_has_no_text_layer() -> None:
    """A blank page is not a statement."""
    assert _parse(blank_statement()).code == "no_text_layer"


def test_words_without_the_layout_are_rejected() -> None:
    """Prose and a missing institution word fail closed."""
    assert _parse(prose_statement()).code == "layout_unrecognized"
    assert _parse(statement_replacing("CETELEM", "OTHER")).code == "layout_unrecognized"


def test_a_missing_header_or_total_is_rejected() -> None:
    """The movement header and the purchases total are required anchors."""
    assert _parse(statement_without("Data")).column == "header"
    assert _parse(statement_without("Compras: -10,50")).column == "purchases"


def test_a_bad_date_and_a_bad_amount_keep_the_cell_text_out() -> None:
    """The error carries the column, and the message is only the code."""
    dated = _parse(statement_replacing("02-01-2024", "01-01-1999"))
    assert dated.code == "bad_date"
    assert dated.column == "booking_date"
    assert "1999" not in str(dated)
    amount = _parse(statement_replacing("-10,50", "nope"))
    assert amount.code == "bad_amount"
    assert amount.column == "amount"
    assert "nope" not in str(amount)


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
