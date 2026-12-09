"""Cash, cashback, and card figures. They do not read the database."""


def estimate(purchases: int, rate: int | None) -> int:
    """Estimate cashback from the programme rate.

    Returns:
        Zero when the programme has no rate.
    """
    if rate is None:
        return 0
    return abs(purchases) * rate // 10000


def cashback_gap(reported: int, estimated: int) -> int:
    """Return reported cashback minus the estimate.

    Returns:
        The minor units.
    """
    return reported - estimated


def unexplained(withdrawn: int, recorded: int) -> int:
    """Return withdrawals that are not itemized cash expenses.

    Returns:
        The minor units.
    """
    return withdrawn - recorded


def card_status(debited: int, settlement: int | None) -> tuple[str, int]:
    """Compare a statement debit with the linked bank line.

    Returns:
        The status and the difference. A missing line keeps the whole debit.
    """
    if settlement is None:
        return "missing_statement", debited
    difference = abs(settlement) - debited
    if difference == 0:
        return "reconciled", 0
    return "amount_mismatch", difference
