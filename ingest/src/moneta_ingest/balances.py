"""Running-balance warnings. A mismatch does not reject the file."""

from moneta_contracts.statements import ParsedLine, StatementNote


def balance_notes(lines: list[ParsedLine]) -> list[StatementNote]:
    """Compare each balance with the previous balance plus the amount.

    Returns:
        One note per row that does not continue the running balance.
    """
    notes: list[StatementNote] = []
    previous: int | None = None
    for line in lines:
        previous = _check(notes, previous, line)
    return notes


def _check(notes: list[StatementNote], previous: int | None, line: ParsedLine) -> int | None:
    """Record a mismatch and return the balance that the next row continues.

    Returns:
        This row's balance, or None when the row has none.
    """
    balance = line.balance_after_minor
    if balance is None:
        return None
    if previous is not None and balance != previous + line.amount_minor:
        notes.append(StatementNote(code="balance_mismatch", row=line.row_no))
    return balance
