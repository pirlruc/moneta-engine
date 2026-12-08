"""Filters for the registered-line list. Every line here is already confirmed."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.sql import Select

from moneta.models import Allocation, AllocationTag, Txn, TxnLink

_LIKE = str.maketrans({"\\": "\\\\", "%": "\\%", "_": "\\_"})


@dataclass(frozen=True)
class TxnDates:
    """Inclusive dates and amounts."""

    start: date | None
    end: date | None
    amount_min: int | None
    amount_max: int | None


@dataclass(frozen=True)
class TxnText:
    """Text and identity filters."""

    kind: str | None
    merchant_key: str | None
    text: str | None
    confirmed_by: UUID | None


@dataclass(frozen=True)
class TxnIds:
    """Identifier filters. An empty tuple does not filter."""

    accounts: tuple[UUID, ...]
    scopes: tuple[UUID, ...]
    categories: tuple[UUID, ...]
    subcategories: tuple[UUID, ...]
    tags: tuple[UUID, ...]


@dataclass(frozen=True)
class TxnFlags:
    """Flags that match a part or a link."""

    source: str | None
    has_split: bool | None
    linked: bool | None


@dataclass(frozen=True)
class TxnQuery:
    """Every filter of one list request."""

    dates: TxnDates
    words: TxnText
    ids: TxnIds
    flags: TxnFlags


def list_txns(
    db: DbSession,
    chosen: TxnQuery,
    cursor: UUID | None,
    limit: int,
) -> tuple[list[Txn], str | None]:
    """Return one page of registered lines, ordered by id.

    Returns:
        The page and the next cursor.
    """
    stmt = _filtered(select(Txn), chosen).order_by(Txn.id)
    if cursor is not None:
        stmt = stmt.where(Txn.id > cursor)
    window = list(db.scalars(stmt.limit(limit + 1)))
    page = window[:limit]
    nxt = None if len(window) <= limit else str(page[-1].id)
    return page, nxt


def _filtered(stmt: Select[Txn], chosen: TxnQuery) -> Select[Txn]:
    """Apply every filter.

    Returns:
        The statement.
    """
    stmt = _dates(stmt, chosen.dates)
    stmt = _words(stmt, chosen.words)
    stmt = _ids(stmt, chosen.ids)
    return _flags(stmt, chosen.flags)


def _dates(stmt: Select[Txn], dates: TxnDates) -> Select[Txn]:
    """Apply the date and amount bounds.

    Returns:
        The statement.
    """
    if dates.start is not None:
        stmt = stmt.where(Txn.value_date >= dates.start)
    if dates.end is not None:
        stmt = stmt.where(Txn.value_date <= dates.end)
    return _amounts(stmt, dates)


def _amounts(stmt: Select[Txn], dates: TxnDates) -> Select[Txn]:
    """Apply the amount bounds.

    Returns:
        The statement.
    """
    if dates.amount_min is not None:
        stmt = stmt.where(Txn.amount_minor >= dates.amount_min)
    if dates.amount_max is not None:
        stmt = stmt.where(Txn.amount_minor <= dates.amount_max)
    return stmt


def _words(stmt: Select[Txn], words: TxnText) -> Select[Txn]:
    """Apply the text filters.

    Returns:
        The statement.
    """
    if words.kind is not None:
        stmt = stmt.where(Txn.txn_type == words.kind)
    if words.merchant_key is not None:
        stmt = stmt.where(Txn.merchant_key == words.merchant_key)
    if words.confirmed_by is not None:
        stmt = stmt.where(Txn.confirmed_by == words.confirmed_by)
    return _text(stmt, words.text)


def _text(stmt: Select[Txn], text: str | None) -> Select[Txn]:
    """Match a folded description. The pattern is escaped.

    Returns:
        The statement.
    """
    if text is None or text == "":
        return stmt
    pattern = f"%{text.translate(_LIKE)}%"
    return stmt.where(Txn.description_norm.ilike(pattern, escape="\\"))


def _ids(stmt: Select[Txn], ids: TxnIds) -> Select[Txn]:
    """Apply the identifier filters.

    Returns:
        The statement.
    """
    stmt = _accounts(stmt, ids.accounts)
    stmt = _scopes(stmt, ids.scopes)
    stmt = _categories(stmt, ids.categories)
    stmt = _subcategories(stmt, ids.subcategories)
    return _tag(stmt, ids.tags)


def _accounts(stmt: Select[Txn], ids: tuple[UUID, ...]) -> Select[Txn]:
    """Keep lines on these accounts.

    Returns:
        The statement.
    """
    if not ids:
        return stmt
    return stmt.where(Txn.account_id.in_(ids))


def _scopes(stmt: Select[Txn], ids: tuple[UUID, ...]) -> Select[Txn]:
    """Keep a line that has a part in these scopes.

    Returns:
        The statement.
    """
    if not ids:
        return stmt
    hit = exists().where(Allocation.txn_id == Txn.id, Allocation.scope_id.in_(ids))
    return stmt.where(hit)


def _categories(stmt: Select[Txn], ids: tuple[UUID, ...]) -> Select[Txn]:
    """Keep a line that has a part in these categories.

    Returns:
        The statement.
    """
    if not ids:
        return stmt
    hit = exists().where(Allocation.txn_id == Txn.id, Allocation.category_id.in_(ids))
    return stmt.where(hit)


def _subcategories(stmt: Select[Txn], ids: tuple[UUID, ...]) -> Select[Txn]:
    """Keep a line that has a part in these subcategories.

    Returns:
        The statement.
    """
    if not ids:
        return stmt
    hit = exists().where(Allocation.txn_id == Txn.id, Allocation.subcategory_id.in_(ids))
    return stmt.where(hit)


def _tag(stmt: Select[Txn], ids: tuple[UUID, ...]) -> Select[Txn]:
    """Keep a line that carries one of the tags.

    Returns:
        The statement.
    """
    if not ids:
        return stmt
    hit = exists().where(
        Allocation.txn_id == Txn.id,
        AllocationTag.allocation_id == Allocation.id,
        AllocationTag.tag_id.in_(ids),
    )
    return stmt.where(hit)


def _flags(stmt: Select[Txn], flags: TxnFlags) -> Select[Txn]:
    """Apply the source, split, and link flags.

    Returns:
        The statement.
    """
    stmt = _source(stmt, flags.source)
    stmt = _split(stmt, flags.has_split)
    return _linked(stmt, flags.linked)


def _source(stmt: Select[Txn], source: str | None) -> Select[Txn]:
    """Keep a line that has a part from this source.

    Returns:
        The statement.
    """
    if source is None:
        return stmt
    hit = exists().where(Allocation.txn_id == Txn.id, Allocation.source == source)
    return stmt.where(hit)


def _split(stmt: Select[Txn], flag: bool | None) -> Select[Txn]:
    """Keep a line whose part count is, or is not, more than one.

    Returns:
        The statement.
    """
    if flag is None:
        return stmt
    count = (
        select(func.count())
        .select_from(Allocation)
        .where(Allocation.txn_id == Txn.id)
        .scalar_subquery()
    )
    return stmt.where(count > 1 if flag else count <= 1)


def _linked(stmt: Select[Txn], flag: bool | None) -> Select[Txn]:
    """Keep a line that is, or is not, on either side of a link.

    Returns:
        The statement.
    """
    if flag is None:
        return stmt
    hit = exists().where(or_(TxnLink.from_txn_id == Txn.id, TxnLink.to_txn_id == Txn.id))
    return stmt.where(hit if flag else ~hit)
