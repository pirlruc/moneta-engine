"""Which side of a link between two registered lines is derived from the other."""

from sqlalchemy import ColumnElement, and_, exists, or_

from moneta.models import Txn, TxnLink

_FROM_DERIVED = ("fx_fee", "refund")
_TO_DERIVED = "cash_withdrawal"


def derived() -> ColumnElement[bool]:
    """Match a registered line whose labels were copied from another line.

    A fee and a refund copy their purchase. A cash mirror copies its withdrawal.

    Returns:
        The condition, on `txn`.
    """
    child = and_(TxnLink.from_txn_id == Txn.id, TxnLink.link_type.in_(_FROM_DERIVED))
    mirror = and_(TxnLink.to_txn_id == Txn.id, TxnLink.link_type == _TO_DERIVED)
    return exists().where(or_(child, mirror))
