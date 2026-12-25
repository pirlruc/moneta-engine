"""Registered purchases, statements, and card debit names that the linkers may read."""

from collections.abc import Collection, Mapping, Sequence
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, Statement, Txn, TxnLink
from moneta.pipeline.labels import Label, parts_of_lines
from moneta.pipeline.subjects import Subject
from moneta.rules.facts import link_line
from moneta_classify.link_model import FxTrace, LinkLine, ParentPart, StatementView
from moneta_classify.pipeline_types import LinkContext
from moneta_contracts.enums import TxnType

_REFUND_DAYS = timedelta(days=120)
_REFUNDABLE = 20
_DAY = timedelta(days=1)
_HOSTS = 200
_DUE_DAYS = timedelta(days=5)
_STATEMENTS = 50
_PURCHASE = TxnType.PURCHASE.value


def link_context(
    db: DbSession,
    subjects: Sequence[Subject],
    held: Mapping[str, Sequence[ParentPart]],
) -> tuple[LinkContext, frozenset[str]]:
    """Gather what the linkers need for these lines.

    Args:
        db: The session.
        subjects: The lines to label. A known duplicate takes the parts of its registered line.
        held: Parts that are already decided for some lines of the batch.

    Returns:
        The context, and the merchants whose purchases have carried a conversion fee. Only
        registered purchases are candidates.
    """
    found = [*_refundable(db, subjects), *_hosts(db, subjects)]
    keys = {item.link.key.merchant_key for item in subjects}
    prior = _prior_fx(db, keys | {txn.merchant_key for txn in found})
    candidates = {str(txn.id): _line(txn, prior) for txn in found}
    known = {item.txn_id: item.link.line_id for item in subjects if item.txn_id is not None}
    ids = {txn.id: str(txn.id) for txn in found} | known
    parts = {ids[key]: _parents(labels) for key, labels in parts_of_lines(db, ids).items()}
    context = LinkContext(
        _statements(db, subjects),
        _settlement_merchants(db),
        parts | dict(held),
        tuple(candidates.values()),
    )
    return context, prior


def _prior_fx(db: DbSession, keys: Collection[str]) -> frozenset[str]:
    """Name the merchants among these that have carried a conversion fee.

    Returns:
        Their keys.
    """
    stmt = (
        select(Txn.merchant_key)
        .join(TxnLink, TxnLink.to_txn_id == Txn.id)
        .where(TxnLink.link_type == "fx_fee", Txn.merchant_key.in_(keys))
        .distinct()
    )
    return frozenset(db.scalars(stmt))


def _of_type(subjects: Sequence[Subject], kind: TxnType) -> list[Subject]:
    """Keep the subjects of one transaction type.

    Returns:
        Them.
    """
    return [item for item in subjects if item.link.txn_type is kind]


def _refundable(db: DbSession, subjects: Sequence[Subject]) -> Sequence[Txn]:
    """Read the recent purchases of the merchants that sent money back.

    Returns:
        At most 20 purchases for each merchant, 120 days back.
    """
    refunds = _of_type(subjects, TxnType.REFUND)
    if not refunds:
        return ()
    keys = {item.link.key.merchant_key for item in refunds}
    days = [item.link.value_date for item in refunds]
    order = (Txn.value_date.desc(), Txn.id.desc())
    position = func.row_number().over(partition_by=Txn.merchant_key, order_by=order)
    ranked = (
        select(Txn.id, position.label("position"))
        .where(
            Txn.txn_type == _PURCHASE,
            Txn.merchant_key.in_(keys),
            Txn.value_date.between(min(days) - _REFUND_DAYS, max(days)),
        )
        .subquery()
    )
    kept = select(ranked.c.id).where(ranked.c.position <= _REFUNDABLE)
    return db.scalars(_ordered(select(Txn).where(Txn.id.in_(kept)))).all()


def _hosts(db: DbSession, subjects: Sequence[Subject]) -> Sequence[Txn]:
    """Read the purchases of the same account and days that have no conversion fee yet.

    Returns:
        At most 200 purchases.
    """
    fees = _of_type(subjects, TxnType.FX_FEE)
    if not fees:
        return ()
    accounts = {UUID(item.owner.account_id) for item in fees}
    days = {item.link.value_date + step for item in fees for step in (-_DAY, timedelta(), _DAY)}
    linked = select(TxnLink.to_txn_id).where(TxnLink.link_type == "fx_fee")
    stmt = select(Txn).where(
        Txn.txn_type == _PURCHASE,
        Txn.account_id.in_(accounts),
        Txn.value_date.in_(days),
        Txn.id.not_in(linked),
    )
    return db.scalars(_ordered(stmt).limit(_HOSTS)).all()


def _ordered(stmt: Select[Txn]) -> Select[Txn]:
    """Put the newest lines first, so that a tie is decided the same way every time.

    Returns:
        The query.
    """
    return stmt.order_by(Txn.value_date.desc(), Txn.id.desc())


def _line(txn: Txn, prior: Collection[str]) -> LinkLine:
    """Describe a registered purchase.

    Returns:
        The line a linker can choose as a parent.
    """
    return link_line(txn, FxTrace(txn.original_currency, txn.merchant_key in prior))


def _parents(labels: list[Label]) -> tuple[ParentPart, ...]:
    """Copy confirmed parts into the shape a child inherits.

    Returns:
        The parent parts.
    """
    return tuple(
        ParentPart(
            item.scope_code,
            item.category_code,
            item.amount_minor,
            item.confidence,
            item.subcategory_code,
        )
        for item in labels
    )


def _statements(db: DbSession, subjects: Sequence[Subject]) -> tuple[StatementView, ...]:
    """Read the unsettled statements that fall due near a direct debit.

    Returns:
        At most 50, each with the debit name of its card.
    """
    days = [item.link.value_date for item in _of_type(subjects, TxnType.DIRECT_DEBIT)]
    if not days:
        return ()
    stmt = (
        select(Statement, Account.settlement_merchant_key)
        .join(Account, Account.id == Statement.account_id)
        .where(Statement.settlement_txn_id.is_(None), _due(min(days), max(days)))
        .order_by(Statement.due_date.desc(), Statement.id)
        .limit(_STATEMENTS)
    )
    return tuple(
        StatementView(str(row.id), row.amount_debited_minor, row.due_date, merchant)
        for row, merchant in db.execute(stmt)
        if row.due_date is not None
    )


def _due(first: date, last: date) -> ColumnElement[bool]:
    """Match a due date within five days of the debits.

    Returns:
        The condition.
    """
    return Statement.due_date.between(first - _DUE_DAYS, last + _DUE_DAYS)


def _settlement_merchants(db: DbSession) -> frozenset[str]:
    """Read the debit names of the card accounts.

    Returns:
        Them.
    """
    stmt = select(Account.settlement_merchant_key).where(
        Account.kind == "credit_card",
        Account.settlement_merchant_key.is_not(None),
    )
    return frozenset(name for name in db.scalars(stmt) if name is not None)
