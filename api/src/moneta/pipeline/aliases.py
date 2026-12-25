"""The stored merchant aliases."""

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import MerchantAlias
from moneta_ingest.normalize import Alias


def stored_aliases(db: DbSession) -> tuple[Alias, ...]:
    """Read the aliases a person saved.

    Returns:
        The patterns. The normalizer applies the priority.
    """
    rows = db.scalars(select(MerchantAlias).order_by(MerchantAlias.id))
    return tuple(Alias(row.pattern, row.is_regex, row.canonical, row.priority) for row in rows)
