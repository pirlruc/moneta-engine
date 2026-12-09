"""Recompute derived merchant keys after an alias change. Source text stays put."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.queue import enqueue
from moneta.models import MerchantAlias, Txn
from moneta.rules.document import ruleset_version
from moneta_contracts.enums import TxnType
from moneta_ingest.normalize import Alias, merchant_key

_KIND = "recompute_merchant_keys"


def queue_recompute(db: DbSession, when: datetime) -> None:
    """Queue one recompute for the ruleset version the alias change just wrote."""
    db.flush()
    payload: dict[str, object] = {"ruleset_version": ruleset_version(db)}
    enqueue(db, _KIND, payload, when)


def recompute(db: DbSession) -> int:
    """Apply the current aliases to every stored merchant key.

    Returns:
        How many keys changed. Descriptions are not written.
    """
    aliases = _aliases(db)
    changed = 0
    for txn in db.scalars(select(Txn)):
        kind = _kind(txn.txn_type)
        if kind is None:
            continue
        key = merchant_key(txn.description_norm, kind, txn.amount_minor, aliases)[0]
        if key == txn.merchant_key:
            continue
        txn.merchant_key = key
        changed += 1
    return changed


def _aliases(db: DbSession) -> tuple[Alias, ...]:
    """The stored aliases, in table order.

    Returns:
        The patterns. Priority is applied by the normalizer.
    """
    rows = db.scalars(select(MerchantAlias))
    return tuple(Alias(row.pattern, row.is_regex, row.canonical, row.priority) for row in rows)


def _kind(raw: str) -> TxnType | None:
    """The stored type, or None when it is not one this build knows.

    Returns:
        The type.
    """
    try:
        return TxnType(raw)
    except ValueError:
        return None
