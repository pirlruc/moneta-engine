"""Resource-limited parse pool."""

import multiprocessing
import resource
from concurrent.futures import Future, ProcessPoolExecutor
from typing import cast

from moneta_contracts.statements import ParsedStatement
from moneta_ingest.errors import ParseError
from moneta_ingest.registry import Parser

_AS_BYTES = 512 * 1024 * 1024
_CPU_SECONDS = 30


class _Pools:
    """The one parse pool. Replaced after a timeout or a worker crash."""

    current: ProcessPoolExecutor | None = None


PARSE_POOL = _Pools()


def _limit_resources() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (_AS_BYTES, _AS_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (_CPU_SECONDS, _CPU_SECONDS))


def _executor() -> ProcessPoolExecutor:
    context = multiprocessing.get_context("forkserver")
    return ProcessPoolExecutor(
        max_workers=2,
        mp_context=context,
        initializer=_limit_resources,
    )


def parse_pool() -> ProcessPoolExecutor:
    """Return the named parse executor, starting it on first use.

    Returns:
        The process pool whose workers limit address space and CPU.
    """
    if PARSE_POOL.current is None:
        PARSE_POOL.current = _executor()
    return PARSE_POOL.current


def run_parser(
    parser: Parser,
    data: bytes,
    timeout_s: float = 20,
) -> ParsedStatement:
    """Run `parser` on `data` in the parse pool.

    Returns:
        The statement the parser returned.
    """
    future = parse_pool().submit(parser, data)
    return _wait(future, timeout_s)


def _wait(future: Future[ParsedStatement], timeout_s: float) -> ParsedStatement:
    try:
        value = cast(object, future.result(timeout=timeout_s))
    except TimeoutError:
        _replace_pool()
        raise ParseError("timeout") from None
    except ParseError:
        raise
    except Exception:
        _replace_pool()
        raise ParseError("layout_unrecognized") from None
    if isinstance(value, ParsedStatement):
        return value
    raise ParseError("layout_unrecognized")


def _replace_pool() -> None:
    current = PARSE_POOL.current
    PARSE_POOL.current = None
    if current is None:
        return
    _stop(current)


def _stop(pool: ProcessPoolExecutor) -> None:
    _end(getattr(pool, "_processes", None))
    pool.shutdown(wait=False, cancel_futures=True)


def _end(raw: object) -> None:
    if isinstance(raw, dict):
        for process in list(raw.values()):
            _terminate(process)


def _terminate(process: object) -> None:
    method = getattr(process, "terminate", None)
    if callable(method):
        method()
