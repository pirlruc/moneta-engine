"""Decide whether a staged line is new, an exact duplicate, or only similar."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    BigInteger,
    BindParameter,
    Boolean,
    ColumnClause,
    Date,
    Integer,
    Select,
    Text,
    and_,
    bindparam,
    column,
    func,
    select,
)
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.sql.selectable import TableValuedAlias

from moneta.models import ImportBatch, ImportRow, Txn
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import NormalizedLine

_WINDOW = timedelta(days=3)
_SIMILAR = 0.6
_Figure = tuple[str, type[BigInteger] | type[Date] | type[Boolean], Sequence[object]]


@dataclass(frozen=True)
class RowFate:
    """How one line enters the inbox. It is not a ledger row."""

    status: str
    skip_reason: str | None
    duplicate_of_txn_id: UUID | None
    duplicate_of_row_id: UUID | None
    possible_duplicate_of: UUID | None


def fates(
    db: DbSession,
    account_id: UUID,
    lines: list[ParsedLine],
    norms: list[NormalizedLine],
) -> list[RowFate]:
    """Compare a file with the ledger and with other open batches.

    Returns:
        One fate per line. An exact duplicate is skipped. A close match stays pending.
    """
    known = _Known(_ledger(db, account_id, norms), _pending(db, account_id, norms))
    found = [_exact(norm, known) for norm in norms]
    unmatched = [index for index, fate in enumerate(found) if fate is None]
    close = _similar(db, account_id, [(index, lines[index], norms[index]) for index in unmatched])
    return [
        fate or RowFate("pending", None, None, None, close.get(index))
        for index, fate in enumerate(found)
    ]


@dataclass(frozen=True)
class _Known:
    """Exact matches already stored for this account."""

    ledger: dict[tuple[bytes, int], UUID]
    pending: dict[tuple[bytes, int], UUID]


def _exact(norm: NormalizedLine, known: _Known) -> RowFate | None:
    """Decide a line that is already stored.

    Returns:
        The skipped fate, or None when nothing holds the same fingerprint and rank.
    """
    key = (norm.fingerprint, norm.occurrence)
    txn_id = known.ledger.get(key)
    if txn_id is not None:
        return RowFate("skipped", "duplicate", txn_id, None, None)
    row_id = known.pending.get(key)
    if row_id is not None:
        return RowFate("skipped", "duplicate", None, row_id, None)
    return None


def _ledger(
    db: DbSession,
    account_id: UUID,
    norms: list[NormalizedLine],
) -> dict[tuple[bytes, int], UUID]:
    """Find registered lines with the same fingerprint and rank.

    Returns:
        Those lines, keyed by fingerprint and occurrence.
    """
    prints = {item.fingerprint for item in norms}
    if not prints:
        return {}
    rows = db.scalars(select(Txn).where(Txn.account_id == account_id, Txn.fingerprint.in_(prints)))
    return {(row.fingerprint, row.occurrence): row.id for row in rows}


def _pending(
    db: DbSession,
    account_id: UUID,
    norms: list[NormalizedLine],
) -> dict[tuple[bytes, int], UUID]:
    """Find pending lines of another open batch.

    Returns:
        Those lines, keyed by fingerprint and occurrence.
    """
    prints = {item.fingerprint for item in norms}
    if not prints:
        return {}
    stmt = waiting_rows(account_id).where(ImportRow.fingerprint.in_(prints))
    return {(row.fingerprint, row.occurrence): row.id for row in db.scalars(stmt)}


def waiting_rows(account_id: UUID) -> Select[ImportRow]:
    """Select the rows of an account that still await a decision in an open batch.

    Returns:
        The query.
    """
    return (
        select(ImportRow)
        .join(ImportBatch, ImportRow.batch_id == ImportBatch.id)
        .where(
            ImportBatch.account_id == account_id,
            ImportBatch.status == "open",
            ImportRow.status == "pending",
        )
    )


def _similar(
    db: DbSession,
    account_id: UUID,
    lines: list[tuple[int, ParsedLine, NormalizedLine]],
) -> dict[int, UUID]:
    """Find, for each line, a registered line that is close but not the same fingerprint.

    A close line has the same amount, a date within three days, a similar description, and
    a balance on exactly one side.

    Returns:
        One such line for each index that has one.
    """
    if not lines:
        return {}
    wanted = _wanted(lines)
    stmt = select(wanted.c.position, Txn.id).join(
        Txn,
        and_(
            Txn.account_id == account_id,
            Txn.amount_minor == wanted.c.amount,
            Txn.value_date.between(wanted.c.first, wanted.c.last),
            Txn.balance_after_minor.is_(None) == wanted.c.balanced,
            func.similarity(Txn.description_norm, wanted.c.description) >= _SIMILAR,
        ),
    )
    found: dict[int, UUID] = {}
    for position, txn_id in db.execute(stmt.order_by(wanted.c.position, Txn.id)):
        found.setdefault(position, txn_id)
    return found


def _wanted(lines: list[tuple[int, ParsedLine, NormalizedLine]]) -> TableValuedAlias:
    """Pass the lines to the database as one table.

    Returns:
        The table: position, amount, the first and last day, description, and whether the
        line carries a balance.
    """
    parsed = [line for _, line, _ in lines]
    columns = (
        ("position", Integer, [index for index, _, _ in lines]),
        ("description", Text, [norm.description_norm for _, _, norm in lines]),
        *_figures(parsed),
    )
    arrays: list[BindParameter[object]] = [
        bindparam(name, values, ARRAY(kind)) for name, kind, values in columns
    ]
    named: list[ColumnClause[object]] = [column(name, kind) for name, kind, _ in columns]
    return func.unnest(*arrays).table_valued(*named).render_derived(name="wanted")


def _figures(
    lines: list[ParsedLine],
) -> tuple[_Figure, ...]:
    """Copy the amounts, days, and balances of the lines into columns.

    Returns:
        The name, type, and values of each column.
    """
    return (
        ("amount", BigInteger, [line.amount_minor for line in lines]),
        ("first", Date, [line.value_date - _WINDOW for line in lines]),
        ("last", Date, [line.value_date + _WINDOW for line in lines]),
        ("balanced", Boolean, [line.balance_after_minor is not None for line in lines]),
    )
