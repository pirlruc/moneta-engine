"""`parity-report` prints monthly totals. It does not register a line."""

import sys
from collections.abc import Sequence
from pathlib import Path

from moneta.reports.book import parts_of, personal_scopes, share_bp
from moneta.reports.parity import report_lines
from moneta_ingest.errors import ParseError
from moneta_ingest.legacy_workbook import read


def parity(argv: Sequence[str]) -> int:
    """Print legacy and corrected totals for one workbook.

    Returns:
        Zero when the lines were printed, or 2 when the command or file is bad.
    """
    if len(argv) != 1 or argv[0].startswith("-"):
        return 2
    try:
        book = read(Path(argv[0]))
    except (ParseError, OSError):
        return 2
    parts, unscoped = parts_of(book)
    personal = personal_scopes(book)
    for line in report_lines(parts, personal, unscoped, share_bp(personal)):
        sys.stdout.write(f"{line}\n")
    return 0
