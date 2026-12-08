"""Read the inbox. These queries do not register a line."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import Select, select, text
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.sql.elements import TextClause

from moneta.models import ImportBatch, ImportRow
from moneta_contracts.api import AllocationDraft

_LIKE = str.maketrans({"\\": "\\\\", "%": "\\%", "_": "\\_"})


@dataclass(frozen=True)
class RowQuery:
    """Which batch, account, and status a list is limited to."""

    batch_id: UUID | None
    account_ids: tuple[UUID, ...]
    status: str | None


@dataclass(frozen=True)
class RowFlags:
    """The proposal filters a list may set."""

    band: str | None
    scope_ids: tuple[UUID, ...]
    default_scope: bool | None
    possible_duplicate: bool | None
    text: str | None


@dataclass(frozen=True)
class RowFilter:
    """The inbox filters a list request may set."""

    query: RowQuery
    flags: RowFlags


def list_rows(
    db: DbSession,
    chosen: RowFilter,
    cursor: UUID | None,
    limit: int,
) -> tuple[list[ImportRow], str | None]:
    """Return one page, plus every other row that shares a confirmation group on it.

    Returns:
        The rows and the cursor of the next page. The cursor is the last id of the
        page window, before grouped siblings are added.
    """
    stmt = _ordered(_filtered(select(ImportRow).join(ImportBatch), chosen), cursor)
    window = list(db.scalars(stmt.limit(limit + 1)))
    page = window[:limit]
    nxt = None if len(window) <= limit or not page else str(page[-1].id)
    return page + _siblings(db, page), nxt


def summary(db: DbSession) -> dict[str, object]:
    """Count pending rows by batch, scope, and month.

    Returns:
        The three groupings. Totals are minor units.
    """
    stmt = select(ImportRow, ImportBatch).join(ImportBatch).where(ImportRow.status == "pending")
    batches: dict[str, list[int]] = {}
    scopes: dict[str, list[int]] = {}
    months: dict[str, list[int]] = {}
    for row, batch in db.execute(stmt):
        _add(batches, str(batch.id), _amount(row))
        month = str(_parsed(row).get("value_date", ""))[:7]
        _add(months, month, _amount(row))
        for scope_code, part_total in _scope_totals(row).items():
            _add(scopes, scope_code, part_total)
    return {
        "batches": _rows(batches, "batch_id"),
        "scopes": _rows(scopes, "scope_code"),
        "months": _rows(months, "month"),
    }


def row_view(row: ImportRow) -> dict[str, object]:
    """Copy the fields the review inbox shows.

    Returns:
        The row document. The fingerprint stays in the database.
    """
    return {
        "id": str(row.id),
        "batch_id": str(row.batch_id),
        "row_no": row.row_no,
        "status": row.status,
        "skip_reason": row.skip_reason,
        "group_id": None if row.group_id is None else str(row.group_id),
        "parsed": row.parsed,
        "proposal": row.proposal,
        "proposal_hash": None if row.proposal_hash is None else row.proposal_hash.hex(),
        "confidence_band": row.confidence_band,
        "edited": row.edited,
    }


def _filtered(stmt: Select[ImportRow], chosen: RowFilter) -> Select[ImportRow]:
    """Apply the request filters.

    Returns:
        The filtered statement.
    """
    query = chosen.query
    flags = chosen.flags
    if query.batch_id is not None:
        stmt = stmt.where(ImportRow.batch_id == query.batch_id)
    if query.account_ids:
        stmt = stmt.where(ImportBatch.account_id.in_(query.account_ids))
    if query.status is not None:
        stmt = stmt.where(ImportRow.status == query.status)
    if flags.band is not None:
        stmt = stmt.where(ImportRow.confidence_band == flags.band)
    return _scopes(_narrow(stmt, flags), flags.scope_ids)


def _narrow(stmt: Select[ImportRow], flags: RowFlags) -> Select[ImportRow]:
    """Apply the proposal-text filters.

    Returns:
        The statement.
    """
    if flags.default_scope is not None:
        flag = "true" if flags.default_scope else "false"
        stmt = stmt.where(_equals(flag))
    if flags.possible_duplicate is True:
        stmt = stmt.where(
            text(
                "import_row.proposal->>'possible_duplicate_of' is not null "
                "and import_row.proposal->>'possible_duplicate_of' <> 'null'"
            )
        )
    if flags.text:
        pattern = f"%{flags.text.translate(_LIKE)}%"
        stmt = stmt.where(_like(pattern))
    return stmt


def _scopes(stmt: Select[ImportRow], scope_ids: tuple[UUID, ...]) -> Select[ImportRow]:
    """Keep rows whose proposal names one of the scopes.

    Returns:
        The statement, unchanged when no scope filter was set.
    """
    if not scope_ids:
        return stmt
    return stmt.where(_scope_clause(scope_ids))


def _scope_clause(scope_ids: tuple[UUID, ...]) -> TextClause:
    """Match a proposal part to a scope id.

    Returns:
        The SQL condition.
    """
    clause = text(
        "exists (select 1 from jsonb_array_elements(import_row.proposal->'allocations') elem "
        "join scope on scope.code = elem->>'scope_code' where scope.id = any(:scope_ids))"
    )
    return clause.bindparams(scope_ids=list(scope_ids))


def _ordered(stmt: Select[ImportRow], cursor: UUID | None) -> Select[ImportRow]:
    """Order by id and start after the cursor.

    Returns:
        The page statement.
    """
    if cursor is not None:
        stmt = stmt.where(ImportRow.id > cursor)
    return stmt.order_by(ImportRow.id)


def _siblings(db: DbSession, page: list[ImportRow]) -> list[ImportRow]:
    """Load confirmation-group members that the page window did not already hold.

    Returns:
        The extra rows.
    """
    groups = {row.group_id for row in page if row.group_id is not None}
    if not groups:
        return []
    held = {row.id for row in page}
    stmt = select(ImportRow).where(ImportRow.group_id.in_(groups), ImportRow.id.notin_(held))
    return list(db.scalars(stmt))


def _add(groups: dict[str, list[int]], key: str, amount: int) -> None:
    """Add one amount to a count and a total."""
    found = groups.setdefault(key, [0, 0])
    found[0] += 1
    found[1] += amount


def _rows(groups: dict[str, list[int]], key_name: str) -> list[dict[str, object]]:
    """Copy one grouping.

    Returns:
        The rows, ordered by the key.
    """
    copied = []
    for key in sorted(groups):
        count, total = groups[key]
        copied.append({key_name: key, "count": count, "total_minor": total})
    return copied


def _equals(value: str) -> TextClause:
    """Compare the default-scope flag to a bound value.

    Returns:
        The condition.
    """
    return text("import_row.proposal->>'default_scope' = :value").bindparams(value=value)


def _like(value: str) -> TextClause:
    """Match a description with a bound pattern.

    Returns:
        The condition.
    """
    return text("import_row.parsed->>'description_norm' ilike :value escape '\\'").bindparams(
        value=value
    )


def _scope_totals(row: ImportRow) -> dict[str, int]:
    """Sum part amounts by scope code.

    Returns:
        One total per scope named on the proposal.
    """
    totals: dict[str, int] = {}
    for part in _proposal_parts(row):
        draft = _draft(part)
        if draft is None:
            continue
        totals[draft.scope_code] = totals.get(draft.scope_code, 0) + draft.amount_minor
    return totals


def _proposal_parts(row: ImportRow) -> list[object]:
    """Return the allocation values stored on a proposal.

    Returns:
        The values, or an empty list.
    """
    raw = {} if row.proposal is None else row.proposal
    parts = raw.get("allocations")
    if not isinstance(parts, list):
        return []
    return list(parts)


def _draft(part: object) -> AllocationDraft | None:
    """Read one allocation when it matches the contract.

    Returns:
        The draft, or None.
    """
    try:
        return AllocationDraft.model_validate(part)
    except ValidationError:
        return None


def _amount(row: ImportRow) -> int:
    """Return the line amount.

    Returns:
        The minor units, or zero when the parsed document has none.
    """
    return _int(_parsed(row).get("amount_minor"))


def _parsed(row: ImportRow) -> dict[str, object]:
    """Return the parsed document.

    Returns:
        The stored object.
    """
    return row.parsed


def _int(value: object) -> int:
    """Read an integer stored in JSON.

    Returns:
        The integer, or zero.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value
