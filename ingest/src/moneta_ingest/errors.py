"""Parser errors that carry a code and a location, never cell contents."""

PARSE_CODES = frozenset({
    "unsupported_type",
    "too_large",
    "layout_unrecognized",
    "header_missing",
    "no_rows",
    "bad_date",
    "bad_amount",
    "balance_mismatch",
    "encrypted_pdf",
    "no_text_layer",
    "timeout",
})


class ParseError(Exception):
    """A file could not be parsed. The message is the code only."""

    def __init__(
        self,
        code: str,
        row: int | None = None,
        column: str | None = None,
    ) -> None:
        self.code = _known(code)
        self.row = row
        self.column = column
        super().__init__(self.code)


class SandboxError(Exception):
    """The parser process could not start. The file was not read."""

    def __init__(self) -> None:
        super().__init__("parser_unavailable")


def _known(code: str) -> str:
    if code not in PARSE_CODES:
        raise ValueError("unknown parse code")
    return code
