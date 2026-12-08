"""Replace the parts of a registered line."""

from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.codes import Resolved, resolve
from moneta.ledger.outcome import Outcome
from moneta.models import Allocation, AllocationTag
from moneta_contracts.api import AllocationDraft, check_allocations
from moneta_contracts.errors import ContractInvalid


def guard(total: int, drafts: list[AllocationDraft]) -> str | None:
    """Refuse an empty split or a mixed sign. The sum is the database trigger.

    Returns:
        A problem code, or None when the sign matches.
    """
    try:
        check_allocations(total, drafts)
    except ContractInvalid as exc:
        return _other(exc)
    return None


def _other(exc: ContractInvalid) -> str | None:
    """Ignore the sum code. The deferred trigger checks the sum at commit.

    Returns:
        The first other code, or None when the only failure is the sum.
    """
    codes = [item.code for item in exc.errors if item.code != "allocation_sum_mismatch"]
    if not codes:
        return None
    return codes[-1]


def prepared(
    db: DbSession,
    total: int,
    drafts: list[AllocationDraft],
) -> list[Resolved] | Outcome:
    """Check the sign and resolve the codes.

    Returns:
        The parts, or a refusal. The sum is left to the trigger.
    """
    code = guard(total, drafts)
    if code is not None:
        return Outcome(422, code, {})
    parts = resolve(db, list(drafts))
    if isinstance(parts, str):
        return Outcome(422, parts, {})
    return parts


def store(db: DbSession, txn_id: UUID, parts: list[Resolved]) -> None:
    """Replace every part of one line. The caller commits."""
    db.execute(delete(Allocation).where(Allocation.txn_id == txn_id))
    for index, part in enumerate(parts):
        _add(db, txn_id, index, part)


def _add(db: DbSession, txn_id: UUID, index: int, part: Resolved) -> None:
    """Insert one part and its tags."""
    row = Allocation(
        txn_id=txn_id,
        position=index,
        amount_minor=part.amount,
        scope_id=part.scope_id,
        category_id=part.category_id,
        subcategory_id=part.subcategory_id,
        beneficiary_id=part.extra.beneficiary_id,
        note=part.extra.note,
        source=part.source,
    )
    db.add(row)
    db.flush()
    for tag_id in part.tags:
        db.add(AllocationTag(allocation_id=row.id, tag_id=tag_id))
