"""Ledger and inbox rows a rule test reads. Nothing here is written."""

from datetime import date
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, Allocation, Category, ImportBatch, ImportRow, Scope, Txn, TxnLink
from moneta.rules.facts import staged_of
from moneta.rules.flags import matched_draft
from moneta_classify.rule_eval import CompiledRuleset, evaluate
from moneta_classify.rule_line import LineAccount, LineText, RuleLine

_CAP = 50_000
_DRAFT = "draft"


def load_rows(
    db: DbSession,
    start: date | None,
    account_ids: list[UUID] | None,
) -> tuple[list[Txn], bool]:
    """Load at most one past the cap so truncation is visible.

    Returns:
        The lines and whether the window was cut.
    """
    stmt = select(Txn).order_by(Txn.id).limit(_CAP + 1)
    if start is not None:
        stmt = stmt.where(Txn.value_date >= start)
    if account_ids:
        stmt = stmt.where(Txn.account_id.in_(account_ids))
    found = list(db.scalars(stmt))
    if len(found) <= _CAP:
        return found, False
    return found[:_CAP], True


def kinds_of(db: DbSession, rows: list[Txn]) -> dict[UUID, str]:
    """Account kind by id.

    Returns:
        The kinds for the scanned accounts.
    """
    ids = {row.account_id for row in rows}
    stmt = select(Account).where(Account.id.in_(ids))
    return {row.id: row.kind for row in db.scalars(stmt)}


def current_parts(db: DbSession, ids: list[UUID]) -> dict[UUID, list[dict[str, object]]]:
    """Current parts keyed by transaction.

    Returns:
        Scope and category codes for each line.
    """
    scopes = {row.id: row.code for row in db.scalars(select(Scope))}
    labels = {row.id: row.code for row in db.scalars(select(Category))}
    found: dict[UUID, list[dict[str, object]]] = {}
    if not ids:
        return found
    stmt = select(Allocation).where(Allocation.txn_id.in_(ids))
    for part in db.scalars(stmt):
        item: dict[str, object] = {
            "scope_code": scopes.get(part.scope_id, ""),
            "category_code": labels.get(part.category_id, ""),
            "amount_minor": part.amount_minor,
            "source": part.source,
        }
        found.setdefault(part.txn_id, []).append(item)
    return found


def linked_ids(db: DbSession, ids: list[UUID]) -> set[UUID]:
    """Transactions that already have a link.

    Returns:
        Both ends of each link in the window.
    """
    found: set[UUID] = set()
    if not ids:
        return found
    stmt = select(TxnLink).where(or_(TxnLink.from_txn_id.in_(ids), TxnLink.to_txn_id.in_(ids)))
    for link in db.scalars(stmt):
        found.add(link.from_txn_id)
        found.add(link.to_txn_id)
    return found


def pending_decided(db: DbSession, ruleset: CompiledRuleset) -> int:
    """Unedited pending rows the draft would decide.

    Returns:
        The count, capped with the scan.
    """
    stmt = (
        select(ImportRow, Account.id, Account.kind)
        .join(ImportBatch, ImportRow.batch_id == ImportBatch.id)
        .join(Account, ImportBatch.account_id == Account.id)
        .where(ImportRow.status == "pending", ImportRow.edited.is_(False))
        .limit(_CAP)
    )
    count = 0
    for row, account_id, kind in db.execute(stmt):
        if _decides(row, str(account_id), str(kind), ruleset):
            count += 1
    return count


def _decides(row: ImportRow, account_id: str, kind: str, ruleset: CompiledRuleset) -> bool:
    """Return whether the draft is the decider for one staged row.

    Returns:
        True when the draft wins.
    """
    line = _parsed(row.parsed, account_id, kind)
    if line is None:
        return False
    result = evaluate(ruleset, line, explain=True)
    return result.decided_by == _DRAFT and matched_draft(result, _DRAFT)


def _parsed(payload: dict[str, object], account_id: str, kind: str) -> RuleLine | None:
    """Read a staged line. A broken document is skipped.

    Returns:
        The line, or None.
    """
    staged = staged_of(payload)
    if staged is None:
        return None
    text = LineText(staged.description, staged.merchant)
    account = LineAccount(account_id, kind, staged.txn_type)
    sign = "debit" if staged.amount < 0 else "credit"
    return RuleLine(text, account, sign, staged.amount, None, staged.booked)
