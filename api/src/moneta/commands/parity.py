"""`parity-report` reads a workbook. It opens no database and needs no setting."""

from moneta.reports.command import parity


def run(args: tuple[str, ...]) -> int:
    """Print the legacy and corrected totals of one workbook.

    Returns:
        Zero when the report was printed, or 2 when the command or file is bad.
    """
    return parity(args)
