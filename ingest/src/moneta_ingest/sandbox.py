"""One parser process with a time limit and an address-space limit."""

import multiprocessing
import resource
from multiprocessing.queues import Queue
from queue import Empty

from moneta_contracts.statements import ParsedStatement
from moneta_ingest.errors import ParseError
from moneta_ingest.registry import Parser


def _limit_resources() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))


def run_parser(parser: Parser, data: bytes, timeout_s: float = 20) -> ParsedStatement:
    """Run `parser` on `data` in a fresh process.

    Returns:
        The statement the parser returned.

    Raises:
        ParseError: The parser failed, or the wait exceeded `timeout_s`.
    """
    context = multiprocessing.get_context("forkserver")
    queue: Queue[str] = context.Queue()
    process = context.Process(target=_invoke, args=(parser, data, queue))
    process.start()
    process.join(timeout_s)
    if process.is_alive():
        process.terminate()
        process.join(1)
        raise ParseError("timeout")
    return _take(queue)


def _invoke(parser: Parser, data: bytes, queue: Queue[str]) -> None:
    _limit_resources()
    _run(parser, data, queue)


_CRASH = (
    AssertionError,
    AttributeError,
    LookupError,
    MemoryError,
    OSError,
    RuntimeError,
    TypeError,
    UnicodeError,
    ValueError,
    ArithmeticError,
)


def _run(parser: Parser, data: bytes, queue: Queue[str]) -> None:
    try:
        statement = parser(data)
    except ParseError as exc:
        queue.put(_failure(exc))
        return
    except _CRASH:
        queue.put("crash")
        return
    queue.put("ok\n" + statement.model_dump_json())


def _failure(exc: ParseError) -> str:
    row = "" if exc.row is None else str(exc.row)
    column = "" if exc.column is None else exc.column
    return f"parse\n{exc.code}\n{row}\n{column}"


def _take(queue: Queue[str]) -> ParsedStatement:
    try:
        text = queue.get_nowait()
    except Empty:
        raise ParseError("layout_unrecognized") from None
    return _decode(text)


def _decode(text: str) -> ParsedStatement:
    kind, _, rest = text.partition("\n")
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
