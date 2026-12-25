"""One parser process with a time limit and an address-space limit."""

import logging
import multiprocessing
import os
import resource
import threading
import time
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess

from moneta_contracts.statements import ParsedStatement
from moneta_ingest.errors import ParseError, SandboxError
from moneta_ingest.registry import Parser

MAX_LINES = 10_000
MAX_RESULT_BYTES = 16 * 1024 * 1024
_CHUNK = 65536
# The end of an answer. JSON text cannot contain it, so a cut answer never looks complete.
_END = b"\0"
# Starting a process also reaps the other children, and closing one frees a descriptor number.
# Two threads doing that at once can read one exit code twice, or close the wrong descriptor.
_LOCK = threading.Lock()


def run_parser(parser: Parser, data: bytes, timeout_s: float = 20) -> ParsedStatement:
    """Run `parser` on `data` in a fresh process. Threads may call this at the same time.

    A parser failure, a result that is too large, or a wait past `timeout_s` is a
    `ParseError`. A parser process that cannot start is a `SandboxError`.

    Returns:
        The statement the parser returned.
    """
    context = multiprocessing.get_context("forkserver")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_invoke, args=(parser, data, sender), daemon=True)
    deadline = time.monotonic() + timeout_s
    with receiver:
        _start(process, sender)
        try:
            message = _read(receiver, deadline)
        finally:
            # First, so that a child blocked on a write gets a broken pipe.
            receiver.close()
            _reap(process)
    return _decode(message)


def _start(process: BaseProcess, sender: Connection) -> None:
    """Start the child, then close this end of its pipe so its death ends the stream.

    Raises:
        SandboxError: The process could not start.
    """
    with _LOCK:
        try:
            process.start()
        except (OSError, EOFError) as exc:
            raise SandboxError from exc
        finally:
            sender.close()


def _read(receiver: Connection, deadline: float) -> bytes:
    """Drain the pipe while the child writes. A whole-message receive could block for ever.

    Returns:
        Every byte the child wrote before it closed its end.

    Raises:
        ParseError: The deadline passed, or the child wrote too much.
    """
    chunks: list[bytes] = []
    size = 0
    while True:
        left = deadline - time.monotonic()
        if left <= 0 or not receiver.poll(left):
            raise ParseError("timeout")
        chunk = os.read(receiver.fileno(), _CHUNK)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_RESULT_BYTES:
            raise ParseError("too_large")
        chunks.append(chunk)


def _reap(process: BaseProcess) -> None:
    """End the child and free its descriptors. Its exit code decides nothing."""
    process.join(0.5)
    if process.is_alive():
        process.terminate()
        process.join(1)
    if process.is_alive():
        process.kill()
        process.join(5)
    with _LOCK:
        if process.is_alive():
            logging.getLogger(__name__).error("parser_process_stuck")
            return
        process.close()


def _invoke(parser: Parser, data: bytes, sender: Connection) -> None:
    """Child entry. Limit the process, silence it, parse, and send one answer.

    Raises:
        SystemExit: The parser failed in an unexpected way. The parent sees an empty answer.
    """
    _limit_resources()
    _mute()
    try:
        _send(sender, _outcome(parser, data))
    except Exception:
        # A library may raise anything, with file bytes in the message. Leave with no traceback.
        raise SystemExit(1) from None


def _limit_resources() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    # A core dump would write the statement to disk.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _mute() -> None:
    """Send the output of the child to nowhere. A library message can quote the file."""
    sink = os.open(os.devnull, os.O_WRONLY)
    os.dup2(sink, 1)
    os.dup2(sink, 2)
    os.close(sink)


def _outcome(parser: Parser, data: bytes) -> str:
    """Parse and describe the result.

    Returns:
        The statement, or the code and location of the parse error.
    """
    try:
        statement = parser(data)
    except ParseError as exc:
        return _failure(exc)
    if len(statement.lines) > MAX_LINES:
        return _failure(ParseError("too_large"))
    return "ok\n" + statement.model_dump_json()


def _send(sender: Connection, text: str) -> None:
    left = memoryview(text.encode() + _END)
    while left:
        left = left[os.write(sender.fileno(), left) :]
    sender.close()


def _failure(exc: ParseError) -> str:
    row = "" if exc.row is None else str(exc.row)
    column = "" if exc.column is None else exc.column
    return f"parse\n{exc.code}\n{row}\n{column}"


def _decode(message: bytes) -> ParsedStatement:
    """Read a complete answer.

    Returns:
        The statement.

    Raises:
        ParseError: The child reported an error, or the answer is absent or cut.
    """
    if not message.endswith(_END):
        raise ParseError("layout_unrecognized")
    kind, _, rest = message.removesuffix(_END).decode().partition("\n")
    if kind == "ok":
        return ParsedStatement.model_validate_json(rest)
    if kind == "parse":
        _raise_parse(rest)
    raise ParseError("layout_unrecognized")


def _raise_parse(text: str) -> None:
    code, row_text, column = text.split("\n", 2)
    row = int(row_text) if row_text else None
    name = column if column else None
    raise ParseError(code, row, name)
