"""Fingerprints and the rank of repeated lines in one file."""

import hashlib
from datetime import date

from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import normalize_lines, occurrences, row_fingerprint
from moneta_ingest.synthetic import synthetic_line, synthetic_statement


def test_fingerprint_joins_the_identifying_fields() -> None:
    """The digest is the hash of the joined fields, and a missing balance is empty."""
    line = ParsedLine(
        row_no=1,
        booking_date=date(2024, 1, 2),
        value_date=date(2024, 1, 3),
        description="LOJA",
        amount_minor=-100,
        currency="EUR",
    )
    digest = row_fingerprint("acct", line, "LOJA")
    payload = "acct|2024-01-02|2024-01-03|-100|EUR|LOJA|"
    assert digest == hashlib.sha256(payload.encode()).digest()
    with_balance = line.model_copy(update={"balance_after_minor": 5})
    assert row_fingerprint("acct", with_balance, "LOJA") != digest


def test_occurrence_counts_earlier_copies() -> None:
    """Each digest is ranked by the copies that came before it."""
    first = b"a"
    second = b"b"
    assert occurrences([first, first, second, first]) == [0, 1, 0, 2]


def test_repeated_lines_share_a_fingerprint() -> None:
    """Two identical lines keep one digest and take ranks 0 and 1."""
    line = synthetic_line(1, 0, -100)
    again = line.model_copy(update={"row_no": 2})
    normalized = normalize_lines("acct", [line, again])
    assert normalized[0].fingerprint == normalized[1].fingerprint
    assert normalized[0].occurrence == 0
    assert normalized[1].occurrence == 1
    assert normalized[0].merchant_key == "LOJA TESTE A"
    assert normalized[0].txn_type == "purchase"


def test_an_existing_reference_survives() -> None:
    """A line reference stays when the description has no SEPA separator."""
    line = ParsedLine(
        row_no=1,
        booking_date=date(2024, 1, 2),
        value_date=date(2024, 1, 3),
        description="MERCADO",
        amount_minor=-100,
        currency="EUR",
        external_ref="keep",
    )
    assert normalize_lines("acct", [line])[0].external_ref == "keep"


def test_synthetic_statement_is_deterministic() -> None:
    """The same row count builds the same descriptions."""
    statement = synthetic_statement(2)
    assert statement.parser == "synthetic"
    assert [line.description for line in statement.lines] == [
        synthetic_line(1, 0, -100).description,
        synthetic_line(2, 1, -200).description,
    ]
