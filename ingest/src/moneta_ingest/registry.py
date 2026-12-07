"""Parser registry. Detection scores arrive with the parsers."""

from collections.abc import Callable

from moneta_contracts.statements import ParsedStatement
from moneta_ingest.sniff import FileKind

Parser = Callable[[bytes], ParsedStatement]
_PARSERS: dict[FileKind, Parser] = {}


def register(kind: FileKind, parser: Parser) -> None:
    """Remember the parser for one kind. A later call replaces it."""
    _PARSERS[kind] = parser


def clear() -> None:
    """Drop every registered parser."""
    _PARSERS.clear()


def parser_for(kind: FileKind) -> Parser | None:
    """Return the parser for `kind`, or None when none is registered.

    Returns:
        The registered callable, or None.
    """
    return _PARSERS.get(kind)
