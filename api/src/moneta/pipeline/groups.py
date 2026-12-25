"""A purchase and its fees are confirmed together."""

from collections.abc import Collection, Mapping
from uuid import UUID


def group_ids(fees: Mapping[str, str], pending: Collection[str]) -> dict[str, UUID]:
    """Group each purchase with its fees, when they still await a decision.

    Args:
        fees: The purchase id of each fee id.
        pending: The ids of the rows that can still be confirmed.

    Returns:
        The group of each grouped row. It is the id of the purchase row.
    """
    found: dict[str, UUID] = {}
    for fee, purchase in fees.items():
        if fee in pending and purchase in pending:
            found[fee] = found[purchase] = UUID(purchase)
    return found
