"""Saved CSV mappings, including the checking-account profile."""

from moneta_contracts.statements import CsvProfile
from moneta_ingest.generic_csv import bankinter_csv_profile, parse_bankinter_csv, parse_csv
from moneta_ingest.sample_profiles import european

_HEADER = "Data Movimento;Data Valor;Descrição;Transacção;Montante;Moeda;Saldo;Taxa Câmbio\n"
_ROWS = (
    "02-01-2024;02-01-2024;COMPRA LOJA TESTE;;-10,50;EUR;89,50;\n"
    "03-01-2024;03-01-2024;COMPRA OUTRA LOJA;-5,00USD;-5,00;EUR;84,50;1,10 (USD/EUR)\n"
    "04-01-2024;04-01-2024;COMPRA LOJA TESTE;;-1,00;EUR;80,00;\n"
    "; ;IGNORE;;;;;\n"
)


def test_checking_csv_matches_the_workbook_amounts() -> None:
    """The semicolon profile reads the same synthetic amounts and warns once."""
    statement = parse_bankinter_csv((_HEADER + _ROWS).encode())
    assert statement.parser == "bankinter_csv"
    assert statement.institution == "Bankinter"
    assert [line.amount_minor for line in statement.lines] == [-1050, -500, -100]
    assert statement.lines[1].original_currency == "USD"
    assert len(statement.notes) == 1
    assert len(statement.lines) == 3


def test_debit_and_credit_columns() -> None:
    """A debit is money out and a credit is money in."""
    profile = CsvProfile(
        delimiter=",",
        encoding="utf-8",
        skip_rows=0,
        header_row=True,
        columns={
            "booking_date": "Booking",
            "value_date": "Value",
            "description": "Text",
            "debit": "Debit",
            "credit": "Credit",
        },
        date_format="%Y-%m-%d",
        decimal_separator=".",
        thousands_separator="",
        amount_sign="as_is",
        default_currency="EUR",
    )
    text = "Booking,Value,Text,Debit,Credit\n2024-01-02,2024-01-02,COMPRA LOJA TESTE,10.50,\n"
    line = parse_csv(text.encode(), profile).lines[0]
    assert line.amount_minor == -1050
    assert line.currency == "EUR"


def test_an_inverted_index_mapping() -> None:
    """Without a header, columns are indexes and the sign can be flipped."""
    profile = bankinter_csv_profile().model_copy(
        update={
            "header_row": False,
            "skip_rows": 1,
            "amount_sign": "invert",
            "columns": {
                "booking_date": "0",
                "value_date": "1",
                "description": "2",
                "amount": "4",
                "currency": "5",
            },
        }
    )
    text = "skip\n02-01-2024;02-01-2024;COMPRA LOJA TESTE;;-10,50;EUR\n"
    line = parse_csv(text.encode(), profile).lines[0]
    assert line.amount_minor == 1050


def test_cp1252_text_is_decoded() -> None:
    """A profile can declare the single-byte encoding."""
    profile = european(
        {
            "booking_date": "Booking",
            "value_date": "Value",
            "description": "Text",
            "amount": "Amount",
        },
        encoding="cp1252",
    )
    body = b"Booking;Value;Text;Amount\n02-01-2024;02-01-2024;LOJA " + bytes((0x80,)) + b";-1,00\n"
    line = parse_csv(body, profile).lines[0]
    assert "€" in line.description


def test_the_default_profile_uses_a_comma_decimal() -> None:
    """A profile without overrides keeps the comma decimal mark."""
    profile = european({
        "booking_date": "Booking",
        "value_date": "Value",
        "description": "Text",
        "amount": "Amount",
    })
    assert profile.decimal_separator == ","
