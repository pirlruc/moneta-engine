"""`parity-report` prints monthly totals. It does not register a line."""

import sys
from collections.abc import Sequence
from pathlib import Path

from moneta.reports.book import parts_of, personal_scopes, share_bp
from moneta.reports.cached import cached_lines
from moneta.reports.parity import report_lines
from moneta_ingest.errors import ParseError
from moneta_ingest.legacy_grid import load_grids
from moneta_ingest.legacy_workbook import read


def parity(argv: Sequence[str]) -> int:
    """Print legacy and corrected totals, and the cached-cell comparison.

    Returns:
        Zero when the lines were printed, or 2 when the command or file is bad.
    """
    if len(argv) != 1 or argv[0].startswith("-"):
        return 2
    path = Path(argv[0])
    try:
        data = path.read_bytes()
        book = read(data)
        grids = load_grids(data)
    except (ParseError, OSError):
        return 2
    parts, unscoped = parts_of(book)
    personal = personal_scopes(book)
    lines = report_lines(parts, personal, unscoped, share_bp(personal))
    for line in (*lines, *cached_lines(parts, grids)):
        sys.stdout.write(f"{line}\n")
    return 0
