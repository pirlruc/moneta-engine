"""Confirmed lines for diagnostics. Reading them does not register a line."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, Allocation, Category, Scope, Subcategory, Txn
from moneta.rules.facts import txn_line
from moneta_classify.rule_facts import ObservedLine

_CAP = 50_000


def observed(db: DbSession, since: date) -> list[ObservedLine]:
    """Load confirmed lines on or after `since`, oldest first, up to the scan cap.

    Returns:
        The lines. A missing account is skipped.
    """
    stmt = (
        select(Txn, Account.kind)
        .join(Account, Account.id == Txn.account_id)
        .where(Txn.value_date >= since, Txn.confirmed_at.is_not(None))
        .order_by(Txn.value_date, Txn.id)
        .limit(_CAP)
    )
    found: list[ObservedLine] = []
    for txn, kind in db.execute(stmt):
        found.append(ObservedLine(txn_line(txn, str(kind)), _structure(db, txn.id)))
    return found


def _structure(db: DbSession, txn_id: UUID) -> str:
    """Join each part as scope, category, and subcategory.

    Returns:
        The shape. Several parts are separated.
    """
    stmt = select(Allocation).where(Allocation.txn_id == txn_id).order_by(Allocation.position)
    return "|".join(_part(db, row) for row in db.scalars(stmt))


def _part(db: DbSession, row: Allocation) -> str:
    """One part's codes.

    Returns:
        Scope, category, and subcategory.
    """
    scope = db.get(Scope, row.scope_id)
    category = db.get(Category, row.category_id)
    sub = ""
    if row.subcategory_id is not None:
        child = db.get(Subcategory, row.subcategory_id)
        sub = "" if child is None else child.code
    scope_code = "joint" if scope is None else scope.code
    category_code = "varias" if category is None else category.code
    return f"{scope_code}/{category_code}/{sub}"
