"""Decide whether a staged line is new, an exact duplicate, or only similar."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.sql.elements import ColumnElement

from moneta.models import ImportBatch, ImportRow, Txn
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import NormalizedLine

_WINDOW = timedelta(days=3)
_SIMILAR = 0.6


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
    pairs = zip(lines, norms, strict=True)
    return [_one(db, account_id, line, norm, known) for line, norm in pairs]


@dataclass(frozen=True)
class _Known:
    """Exact matches already stored for this account."""

    ledger: dict[tuple[bytes, int], UUID]
    pending: dict[tuple[bytes, int], UUID]


def _one(
    db: DbSession,
    account_id: UUID,
    line: ParsedLine,
    norm: NormalizedLine,
    known: _Known,
) -> RowFate:
    """Decide one line.

    Returns:
        The fate.
    """
    key = (norm.fingerprint, norm.occurrence)
    txn_id = known.ledger.get(key)
    if txn_id is not None:
        return RowFate("skipped", "duplicate", txn_id, None, None)
    row_id = known.pending.get(key)
    if row_id is not None:
        return RowFate("skipped", "duplicate", None, row_id, None)
    return RowFate("pending", None, None, None, _similar(db, account_id, line, norm))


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
    line: ParsedLine,
    norm: NormalizedLine,
) -> UUID | None:
    """Find a registered line that is close but not the same fingerprint.

    Returns:
        That line, when exactly one side has a balance.
    """
    start = line.value_date - _WINDOW
    end = line.value_date + _WINDOW
    stmt = select(Txn.id).where(
        Txn.account_id == account_id,
        Txn.amount_minor == line.amount_minor,
        Txn.value_date >= start,
        Txn.value_date <= end,
        _balance_differs(line),
        _alike(norm.description_norm),
    )
    return db.scalars(stmt.limit(1)).first()


def _balance_differs(line: ParsedLine) -> ColumnElement[bool]:
    """True when the registered line's balance is on the other side of missing.

    Returns:
        The SQL condition.
    """
    if line.balance_after_minor is None:
        return Txn.balance_after_minor.is_not(None)
    return Txn.balance_after_minor.is_(None)


def _alike(description: str) -> ColumnElement[bool]:
    """True when the trigram similarity clears the review threshold.

    Returns:
        The SQL condition.
    """
    return func.similarity(Txn.description_norm, description) >= _SIMILAR
