"""Rejected CSV shapes. No personal file is read."""

import pytest

from moneta_ingest.errors import ParseError
from moneta_ingest.generic_csv import bankinter_csv_profile, parse_csv
from moneta_ingest.sample_profiles import european

_HEADER = "Data Movimento;Data Valor;Descrição;Transacção;Montante;Moeda;Saldo;Taxa Câmbio\n"


def test_a_missing_title_is_rejected() -> None:
    """A header that lacks a mapped column is not a usable file."""
    with pytest.raises(ParseError) as caught:
        parse_csv(b"Other\n", bankinter_csv_profile())
    assert caught.value.code == "header_missing"
    with pytest.raises(ParseError) as undecoded:
        parse_csv(b"\xff", bankinter_csv_profile())
    assert undecoded.value.code == "unsupported_type"


def test_rejected_csv_cells() -> None:
    """Bad dates, amounts, and currencies name the column."""
    profile = bankinter_csv_profile()
    dated_row = f"{_HEADER}32-01-2024;02-01-2024;COMPRA LOJA TESTE;;-1,00;EUR;;\n"
    with pytest.raises(ParseError) as dated:
        parse_csv(dated_row.encode(), profile)
    assert dated.value.column == "booking_date"
    blank_row = f"{_HEADER}02-01-2024;02-01-2024;;;-1,00;EUR;;\n"
    with pytest.raises(ParseError) as blank:
        parse_csv(blank_row.encode(), profile)
    assert blank.value.column == "description"
    priced_row = f"{_HEADER}02-01-2024;02-01-2024;COMPRA LOJA TESTE;;nope;EUR;;\n"
    with pytest.raises(ParseError) as priced:
        parse_csv(priced_row.encode(), profile)
    assert priced.value.column == "amount"
    currency_row = f"{_HEADER}02-01-2024;02-01-2024;COMPRA LOJA TESTE;;-1,00;euro;;\n"
    with pytest.raises(ParseError) as currency:
        parse_csv(currency_row.encode(), profile)
    assert currency.value.column == "currency"


def test_rejected_csv_shapes() -> None:
    """An empty file, a bad index, a short row, and a blank amount are rejected."""
    profile = bankinter_csv_profile()
    with pytest.raises(ParseError) as empty_file:
        parse_csv(b"", profile)
    assert empty_file.value.code == "header_missing"
    blank_currency = f"{_HEADER}02-01-2024;02-01-2024;COMPRA LOJA TESTE;;-1,00;;;\n"
    assert parse_csv(blank_currency.encode(), profile).lines[0].currency == "EUR"
    indexed = european(
        {"booking_date": "a", "value_date": "1", "description": "2", "amount": "3"},
        header_row=False,
    )
    with pytest.raises(ParseError) as indexes:
        parse_csv(b"02-01-2024;02-01-2024;COMPRA LOJA TESTE;-1,00\n", indexed)
    assert indexes.value.code == "header_missing"
    with pytest.raises(ParseError) as short_row:
        parse_csv(f"{_HEADER}02-01-2024;02-01-2024\n".encode(), profile)
    assert short_row.value.column == "description"
    empty_amount = f"{_HEADER}02-01-2024;02-01-2024;COMPRA LOJA TESTE;;;EUR;;\n"
    with pytest.raises(ParseError) as missing_amount:
        parse_csv(empty_amount.encode(), profile)
    assert missing_amount.value.column == "amount"
