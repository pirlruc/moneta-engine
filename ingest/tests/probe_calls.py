"""Picklable parsers the sandbox tests submit to the process pool."""

import time
from datetime import date
from typing import cast

from moneta_contracts.statements import ParsedLine, ParsedStatement
from moneta_ingest.errors import ParseError


def probe_statement(data: bytes) -> ParsedStatement:
    """Return one synthetic line."""
    del data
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
    """Fail with a located amount error."""
    del data
    raise ParseError("bad_amount", row=4, column="amount")


def probe_crash(data: bytes) -> ParsedStatement:
    """Fail with the raw bytes in the message."""
    raise RuntimeError(data.decode("utf-8", errors="replace"))


def probe_sleep(data: bytes) -> ParsedStatement:
    """Block until the pool stops the worker."""
    del data
    while True:
        time.sleep(1)


def probe_wrong(data: bytes) -> ParsedStatement:
    """Return a value that is not a statement."""
    del data
    return cast(ParsedStatement, "nope")
