"""Picklable parsers the sandbox tests submit to a parser process."""

import time
from datetime import date

from moneta_contracts.statements import ParsedLine, ParsedStatement
from moneta_ingest.errors import ParseError


def probe_statement(data: bytes) -> ParsedStatement:
    """Return one synthetic line.

    Returns:
        A one-line statement.
    """
    _ = data
    line = ParsedLine(
        row_no=1,
        booking_date=date(2024, 1, 2),
        value_date=date(2024, 1, 2),
        description="Probe",
        amount_minor=100,
        currency="EUR",
    )
    return ParsedStatement(parser="probe", institution="Probe", lines=[line])


def probe_amount(data: bytes) -> ParsedStatement:
    """Fail with a located amount error.

    Raises:
        ParseError: Always, with a row and a column name.
    """
    _ = data
    raise ParseError("bad_amount", row=4, column="amount")


def probe_crash(data: bytes) -> ParsedStatement:
    """Fail with the raw bytes in the message.

    Raises:
        RuntimeError: Always.
    """
    raise RuntimeError(data.decode("utf-8", errors="replace"))


def probe_sleep(data: bytes) -> ParsedStatement:
    """Wait, then return one synthetic line.

    Returns:
        The synthetic statement, after the wait.
    """
    _ = data
    time.sleep(30)
    return probe_statement(b"")
