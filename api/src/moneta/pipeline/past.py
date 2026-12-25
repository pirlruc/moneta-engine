"""The confirmed lines that may vote for a proposal. A staged row is never one of them."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.links import derived
from moneta.models import Txn
from moneta.pipeline.labels import Label, parts_of_lines
from moneta.pipeline.subjects import Subject
from moneta.rules.facts import sign_of
from moneta_classify.evaluate import months_before
from moneta_classify.history_types import PastLine, PastPart

_MONTHS = 24
_KEPT = 50


@dataclass(frozen=True)
class History:
    """The voting lines, and the merchants and signs that had more than the query keeps."""

    past: tuple[PastLine, ...] = ()
    capped: frozenset[tuple[str, str]] = frozenset()


def history(db: DbSession, subjects: Sequence[Subject]) -> History:
    """Read the newest confirmed lines of every merchant among the subjects.

    A line whose labels a link copied from another line does not vote.

    Returns:
        At most 50 lines for each merchant and sign, inside 24 months.
    """
    if not subjects:
        return History()
    groups = _grouped(db.scalars(_newest(subjects)).all())
    kept = [txn for found in groups.values() for txn in found[:_KEPT]]
    parts = parts_of_lines(db, [txn.id for txn in kept])
    past = tuple(_past(txn, parts[txn.id]) for txn in kept if txn.id in parts)
    return History(past, _capped(groups))


def _capped(groups: dict[tuple[str, str], list[Txn]]) -> frozenset[tuple[str, str]]:
    """Name the groups that had more lines than are kept.

    Returns:
        Their merchants and signs.
    """
    return frozenset(key for key, found in groups.items() if len(found) > _KEPT)


def _grouped(lines: Sequence[Txn]) -> dict[tuple[str, str], list[Txn]]:
    """Group lines by merchant and sign, keeping their order.

    Returns:
        The groups.
    """
    groups: defaultdict[tuple[str, str], list[Txn]] = defaultdict(list)
    for txn in lines:
        groups[txn.merchant_key, sign_of(txn.amount_minor)].append(txn)
    return groups


def _newest(subjects: Sequence[Subject]) -> Select[Txn]:
    """Rank the lines of each merchant and sign, newest first.

    Returns:
        The newest lines of each group, and one more that shows the group has more.
    """
    since = months_before(min(item.link.value_date for item in subjects), _MONTHS)
    keys = {item.link.key.merchant_key for item in subjects}
    order = (Txn.value_date.desc(), Txn.id.desc())
    position = func.row_number().over(
        partition_by=(Txn.merchant_key, Txn.amount_minor < 0), order_by=order
    )
    ranked = (
        select(Txn.id, position.label("position"))
        .where(Txn.merchant_key.in_(keys), Txn.value_date >= since, ~derived())
        .subquery()
    )
    newest = select(ranked.c.id).where(ranked.c.position <= _KEPT + 1)
    return select(Txn).where(Txn.id.in_(newest)).order_by(*order)


def _past(txn: Txn, parts: list[Label]) -> PastLine:
    """Copy one confirmed line.

    Returns:
        The line the history matcher reads.
    """
    copied = tuple(
        PastPart(part.scope_code, part.category_code, part.subcategory_code, part.amount_minor)
        for part in parts
    )
    sign = sign_of(txn.amount_minor)
    return PastLine(txn.merchant_key, sign, txn.value_date, copied, str(txn.id))
