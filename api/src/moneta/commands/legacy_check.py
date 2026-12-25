"""`legacy-check` counts what a workbook holds. It opens no database and needs no setting."""

from pathlib import Path

from moneta.commands import USAGE, Refused
from moneta.reports.check import check_lines
from moneta_ingest.errors import ParseError

_REFUSED = 4


def run(args: tuple[str, ...]) -> int:
    """Print the counts and the parity of one workbook.

    Returns:
        Zero when a migration would run, 4 when it would be refused, or 2 for a
        bad command or file.

    Raises:
        Refused: The command or the file is not usable.
    """
    if len(args) != 1 or args[0].startswith("-"):
        raise Refused(USAGE, "usage: moneta legacy-check WORKBOOK")
    try:
        lines, refused = check_lines(Path(args[0]).read_bytes())
    except OSError:
        raise Refused(USAGE, "file_unreadable") from None
    except ParseError as error:
        raise Refused(USAGE, error.code) from None
    print("\n".join(lines))
    return _REFUSED if refused else 0
