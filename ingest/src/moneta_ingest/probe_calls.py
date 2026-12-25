"""Picklable parsers the sandbox tests submit to a parser process."""

import logging
import os
import select
import signal
import sys
import time
import zlib
from datetime import date
from multiprocessing.connection import Connection
from pathlib import Path

from moneta_contracts.statements import ParsedLine, ParsedStatement
from moneta_ingest.errors import ParseError
from moneta_ingest.registry import Parser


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


def probe_long(data: bytes) -> ParsedStatement:
    """Return as many synthetic lines as the bytes say.

    Returns:
        A statement whose JSON is larger than a pipe buffer for a few hundred lines.
    """
    one = probe_statement(data).lines[0]
    lines = [one.model_copy(update={"row_no": row}) for row in range(1, int(data) + 1)]
    return ParsedStatement(parser="probe", institution="Probe", lines=lines)


def probe_zlib(data: bytes) -> ParsedStatement:
    """Fail as a damaged archive does, with the bytes in the message.

    Raises:
        zlib.error: Always. It derives from `Exception` and from nothing narrower.
    """
    raise zlib.error(data)


def probe_chatty(data: bytes) -> ParsedStatement:
    """Write the bytes to every stream a library could use, then succeed.

    Returns:
        The synthetic statement.
    """
    text = data.decode()
    logging.getLogger("probe").warning(text)
    print(text, flush=True)
    print(text, file=sys.stderr, flush=True)
    return probe_statement(data)


def probe_half_message(parser: Parser, data: bytes, sender: Connection) -> None:
    """Stand in for the child entry: die in the middle of the answer."""
    _ = parser, data
    os.write(sender.fileno(), b'ok\n{"parser": "pro')
    os.kill(os.getpid(), signal.SIGKILL)


def probe_gated(data: bytes) -> ParsedStatement:
    """Signal that a parse started, then wait until the test allows it to finish.

    The last line of the bytes names a folder with two named pipes. The probe writes one byte
    to `started`, and returns once `release` holds a byte, or after five seconds.

    Returns:
        The synthetic statement.
    """
    folder = Path(data.decode().splitlines()[-1].lstrip(";"))
    started = os.open(folder / "started", os.O_WRONLY)
    os.write(started, b"s")
    os.close(started)
    release = os.open(folder / "release", os.O_RDONLY | os.O_NONBLOCK)
    select.select([release], [], [], 5)
    os.close(release)
    return probe_statement(data)
