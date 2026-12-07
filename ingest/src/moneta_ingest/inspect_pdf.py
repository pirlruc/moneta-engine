"""Print word positions for a local PDF. Nothing is written to disk."""

import sys
from pathlib import Path

from moneta_ingest.errors import ParseError
from moneta_ingest.pdf_words import read_document


def format_inspect(data: bytes) -> str:
    """Format page count and word positions.

    Returns:
        The text report.
    """
    document = read_document(data)
    lines = [f"pages: {document.pages}", f"words: {len(document.words)}"]
    for word in document.words:
        lines.append(f"p{word.page} x={word.x0:.1f} top={word.top:.1f} {word.text}")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    """Print the report for one local path.

    Returns:
        Zero on success, 1 when the file cannot be read as a PDF, 2 on usage.
    """
    if len(argv) != 2:
        return 2
    try:
        data = Path(argv[1]).read_bytes()
    except OSError:
        return 2
    try:
        sys.stdout.write(format_inspect(data))
    except ParseError as exc:
        sys.stderr.write(f"{exc.code}\n")
        return 1
    return 0
