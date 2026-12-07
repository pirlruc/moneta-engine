"""Accept an upload. Parsing does not register a ledger line."""

from moneta_contracts.statements import ParsedStatement
from moneta_ingest.errors import ParseError
from moneta_ingest.registry import parser_for
from moneta_ingest.sandbox import run_parser
from moneta_ingest.sniff import sniff


def read_upload(data: bytes, *, timeout_s: float = 20) -> ParsedStatement:
    """Sniff an upload and run its parser when one is registered.

    The ledger is unchanged. A later confirmation is what registers a line.

    Returns:
        The parsed statement.

    Raises:
        ParseError: The bytes are rejected, no parser is registered, or parsing fails.
    """
    parser = parser_for(sniff(data))
    if parser is None:
        raise ParseError("layout_unrecognized")
    return run_parser(parser, data, timeout_s)
