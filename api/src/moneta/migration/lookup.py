"""What an apply run must know about the database, read once and not once per row."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import insert, inspect, select
from sqlalchemy.orm import Session as DbSession

from moneta.migration.curate import scope_role
from moneta.models import (
    Allocation,
    AllocationTag,
    Base,
    Category,
    LegacyLabelMap,
    LegacyOverlap,
    Scope,
    Txn,
    TxnLink,
)

_SETTLEMENT = "Despesas Cartão Crédito"
_Print = tuple[UUID, bytes, int]
_Staged = tuple[str, int, int]


@dataclass
class Lookup:
    """Names and stored rows, by the key a workbook row carries."""

    joint: UUID
    scopes: dict[str, UUID]
    categories: dict[str, UUID]
    maps: dict[tuple[str, str], tuple[UUID | None, tuple[UUID, ...]]]
    stored: set[_Print]
    staged: set[_Staged]

    def scope(self, label: str) -> UUID:
        """Return the scope of a workbook label.

        Returns:
            The id.
        """
        if scope_role(label) == "joint":
            return self.joint
        return self.scopes[label]


def load(db: DbSession) -> Lookup:
    """Read the names and the fingerprints already stored.

    Returns:
        The lookup.
    """
    scopes = db.execute(select(Scope.code, Scope.legacy_label, Scope.id)).all()
    return Lookup(
        joint=next(row.id for row in scopes if row.code == "joint"),
        scopes={row.legacy_label: row.id for row in scopes if row.legacy_label},
        categories=_categories(db),
        maps=_maps(db),
        stored=_stored(db),
        staged=_staged(db),
    )


@dataclass
class Batch:
    """New rows, written together. The order of `save` follows the references."""

    lines: list[Txn] = field(default_factory=list)
    parts: list[Allocation] = field(default_factory=list)
    tags: list[AllocationTag] = field(default_factory=list)
    links: list[TxnLink] = field(default_factory=list)
    staged: list[LegacyOverlap] = field(default_factory=list)

    def part(self, part: Allocation, tags: tuple[UUID, ...]) -> None:
        """Add one allocation and its tags."""
        part.id = uuid4()
        self.parts.append(part)
        self.tags.extend(AllocationTag(allocation_id=part.id, tag_id=tag) for tag in tags)

    def save(self, db: DbSession) -> None:
        """Insert everything, then empty the batch."""
        for rows in (self.lines, self.parts, self.tags, self.links, self.staged):
            insert_all(db, rows)
            rows.clear()


def insert_all(db: DbSession, rows: Sequence[Base]) -> None:
    """Insert rows of one table in pages, without reading any back.

    The unit of work would send one statement per row, because the key has a
    database default and it waits for each value.
    """
    if not rows:
        return
    model = type(rows[0])
    names = [column.key for column in inspect(model).column_attrs]
    values = [{name: row.__dict__[name] for name in names if name in row.__dict__} for row in rows]
    db.execute(insert(model).execution_options(render_nulls=True), values)


def settlements(db: DbSession) -> dict[date, list[UUID]]:
    """Return the bank settlement lines that no card line is linked to, by value date.

    Returns:
        The line ids.
    """
    taken = select(TxnLink.from_txn_id).where(TxnLink.link_type == "card_settlement")
    stmt = (
        select(Txn.value_date, Txn.id)
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Category, Category.id == Allocation.category_id)
        .where(Category.legacy_name == _SETTLEMENT, Txn.id.not_in(taken))
        .order_by(Txn.id)
    )
    found: dict[date, list[UUID]] = {}
    for day, txn_id in db.execute(stmt):
        ids = found.setdefault(day, [])
        if txn_id not in ids:
            ids.append(txn_id)
    return found


def _categories(db: DbSession) -> dict[str, UUID]:
    """Return the category ids by legacy name.

    Returns:
        The ids.
    """
    stmt = select(Category.legacy_name, Category.id).where(Category.legacy_name.is_not(None))
    return {str(name): found for name, found in db.execute(stmt)}


def _maps(db: DbSession) -> dict[tuple[str, str], tuple[UUID | None, tuple[UUID, ...]]]:
    """Return the label map.

    Returns:
        Subcategory and tags by category and label.
    """
    return {
        (row.legacy_category, row.legacy_label): (row.subcategory_id, tuple(row.tag_ids))
        for row in db.scalars(select(LegacyLabelMap))
    }


def _stored(db: DbSession) -> set[_Print]:
    """Return the fingerprints of the registered lines.

    Returns:
        Account, digest, and occurrence.
    """
    stmt = select(Txn.account_id, Txn.fingerprint, Txn.occurrence)
    return {(account, bytes(digest), rank) for account, digest, rank in db.execute(stmt)}


def _staged(db: DbSession) -> set[_Staged]:
    """Return the keys of the staged rows.

    Returns:
        Source, row number, and amount.
    """
    stmt = select(LegacyOverlap.source, LegacyOverlap.row_no, LegacyOverlap.amount_minor)
    return set(db.execute(stmt).tuples())
