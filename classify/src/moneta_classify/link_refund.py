"""Propose refund links. No parent means history may suggest a category."""

from collections.abc import Mapping, Sequence
from datetime import date

from moneta_classify.link_inherit import inherit
from moneta_classify.link_model import LinkLine, ParentPart, ProposedLink, RefundProposal
from moneta_contracts.enums import ConfidenceBand, LinkType, TxnType

_WINDOW = 120


def propose_refunds(
    lines: Sequence[LinkLine],
    parts: Mapping[str, Sequence[ParentPart]],
    candidates: Sequence[LinkLine] = (),
) -> list[RefundProposal]:
    """Link each refund to its most recent large enough purchase.

    A candidate is a registered purchase. On the same day a line of the batch wins.

    Returns:
        One proposal per refund line. A refund with no purchase asks for history.
    """
    shops: dict[str, list[tuple[int, LinkLine]]] = {}
    for index, line in enumerate((*candidates, *lines)):
        shops.setdefault(line.key.merchant_key, []).append((index, line))
    return [
        _one(line, shops.get(line.key.merchant_key, []), parts)
        for line in lines
        if line.txn_type is TxnType.REFUND
    ]


def _one(
    refund: LinkLine,
    rows: Sequence[tuple[int, LinkLine]],
    parts: Mapping[str, Sequence[ParentPart]],
) -> RefundProposal:
    """Propose one refund.

    Returns:
        The link, or a history request capped at medium.
    """
    parent = _latest(refund, rows)
    if parent is None:
        return RefundProposal(None, True, ConfidenceBand.MEDIUM)
    inherited = inherit(refund.amount_minor, parts.get(parent.line_id, ()))
    link = ProposedLink(refund.line_id, parent.line_id, LinkType.REFUND, tuple(inherited))
    return RefundProposal(link, False, None)


def _latest(refund: LinkLine, rows: Sequence[tuple[int, LinkLine]]) -> LinkLine | None:
    """Choose the latest purchase that can host the refund.

    Returns:
        The purchase, or None.
    """
    best: tuple[date, int, LinkLine] | None = None
    for index, line in rows:
        if not _hosts(refund, line):
            continue
        rank = (line.value_date, index, line)
        if best is None or (rank[0], rank[1]) > (best[0], best[1]):
            best = rank
    if best is None:
        return None
    return best[2]


def _hosts(refund: LinkLine, line: LinkLine) -> bool:
    """Return whether a purchase is recent enough and large enough.

    Returns:
        True when the purchase can host the refund.
    """
    if line.txn_type is not TxnType.PURCHASE:
        return False
    if line.value_date > refund.value_date:
        return False
    if (refund.value_date - line.value_date).days > _WINDOW:
        return False
    return abs(line.amount_minor) >= abs(refund.amount_minor)
