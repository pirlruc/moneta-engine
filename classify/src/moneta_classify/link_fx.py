"""Propose FX-fee links. A proposal does not register either line."""

from collections.abc import Mapping, Sequence
from fractions import Fraction

from moneta_classify.link_inherit import inherit
from moneta_classify.link_model import LinkLine, ParentPart, ProposedLink
from moneta_classify.link_ratio import RatioBand, best_line, by_day, neighbours, same_account_day
from moneta_contracts.enums import LinkType, TxnType

_CONVERSION = "TAXA DE CONVERSAO"
_STAMP = "IMPOSTO DO SELO SOBRE TAXA DE CONVERSAO"
_FEE = RatioBand(Fraction(1, 100), Fraction(3, 1000))
_STAMP_BAND = RatioBand(Fraction(1, 25), Fraction(1, 100))


def propose_fx(
    lines: Sequence[LinkLine],
    parts: Mapping[str, Sequence[ParentPart]],
    candidates: Sequence[LinkLine] = (),
) -> list[ProposedLink]:
    """Link conversion fees to purchases, then stamp duty back to that purchase.

    A candidate is a registered purchase. It can host a fee and is never a fee itself.
    A line of the batch wins an exact tie with a candidate.

    Returns:
        The proposed links. A fee with no host is omitted.
    """
    rows = list(enumerate(lines))
    hosting = list(enumerate((*lines, *candidates)))
    taken: set[str] = set()
    conversions = _link_purchases(rows, hosting, taken, parts)
    hosts = {item.from_id: item.to_id for item in conversions}
    stamps = _link_stamps(rows, taken, parts, hosts)
    return [*conversions, *stamps]


def _link_purchases(
    rows: Sequence[tuple[int, LinkLine]],
    hosting: Sequence[tuple[int, LinkLine]],
    taken: set[str],
    parts: Mapping[str, Sequence[ParentPart]],
) -> list[ProposedLink]:
    """Match each conversion fee to one purchase.

    Returns:
        The purchase links.
    """
    found: list[ProposedLink] = []
    days = by_day(hosting)
    for _index, fee in _named(rows, _CONVERSION):
        parent = best_line(fee, neighbours(days, fee), taken, _FEE, _purchase)
        if parent is None:
            continue
        taken.add(parent.line_id)
        found.append(_link(fee, parent.line_id, parts))
    return found


def _link_stamps(
    rows: Sequence[tuple[int, LinkLine]],
    taken: set[str],
    parts: Mapping[str, Sequence[ParentPart]],
    hosts: Mapping[str, str],
) -> list[ProposedLink]:
    """Match stamp duty to a conversion fee and inherit that fee's purchase.

    Returns:
        The stamp links. A fee that was not itself linked is skipped.
    """
    found: list[ProposedLink] = []
    days = by_day(rows)
    for _index, fee in _named(rows, _STAMP):
        host = best_line(fee, neighbours(days, fee), taken, _STAMP_BAND, _conversion)
        if host is None or host.line_id not in hosts:
            continue
        taken.add(host.line_id)
        found.append(_link(fee, hosts[host.line_id], parts))
    return found


def _named(
    rows: Sequence[tuple[int, LinkLine]],
    description: str,
) -> list[tuple[int, LinkLine]]:
    """Return the named lines, earliest first.

    Returns:
        The matching rows.
    """
    chosen = [(index, line) for index, line in rows if line.description_norm == description]
    return sorted(chosen, key=lambda item: (item[1].value_date, item[0]))


def _purchase(fee: LinkLine, line: LinkLine) -> bool:
    """Return whether a purchase can host a conversion fee.

    Returns:
        True for a nearby purchase with a foreign currency or a prior fee.
    """
    if line.txn_type is not TxnType.PURCHASE:
        return False
    if not same_account_day(fee, line):
        return False
    return line.fx.original_currency is not None or line.fx.prior_fx


def _conversion(fee: LinkLine, line: LinkLine) -> bool:
    """Return whether a line is the conversion fee a stamp can chain through.

    Returns:
        True for a nearby conversion fee on the same account.
    """
    if line.description_norm != _CONVERSION:
        return False
    return same_account_day(fee, line)


def _link(
    fee: LinkLine,
    parent_id: str,
    parts: Mapping[str, Sequence[ParentPart]],
) -> ProposedLink:
    """Build one fee link and copy the purchase split.

    Returns:
        The proposal.
    """
    inherited = inherit(fee.amount_minor, parts.get(parent_id, ()))
    return ProposedLink(fee.line_id, parent_id, LinkType.FX_FEE, tuple(inherited))
