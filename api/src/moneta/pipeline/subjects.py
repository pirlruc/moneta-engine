"""The lines a proposal is built for, with the facts of their account."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, ImportRow, Scope
from moneta.rules.facts import staged_of
from moneta_classify.link_model import FxTrace, LineKey, LinkLine
from moneta_contracts.enums import TxnType
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import NormalizedLine


@dataclass(frozen=True)
class Owner:
    """The account a line belongs to."""

    account_id: str
    kind: str
    scope_code: str
    member_id: UUID | None


@dataclass(frozen=True)
class Subject:
    """One line to label.

    `txn_id` names the registered line this one already is, when it is a known duplicate.
    """

    link: LinkLine
    owner: Owner
    txn_id: UUID | None = None


def owner_of(db: DbSession, account: Account) -> Owner:
    """Read the facts of an account.

    Returns:
        The owner. An account without a default scope has an empty scope code.
    """
    scope = None
    if account.default_scope_id is not None:
        stmt = select(Scope).where(Scope.id == account.default_scope_id)
        scope = db.scalars(stmt).first()
    code = "" if scope is None else scope.code
    member = None if scope is None else scope.member_id
    return Owner(str(account.id), account.kind, code, member)


def of_line(
    owner: Owner,
    line_id: str,
    line: ParsedLine,
    norm: NormalizedLine,
) -> Subject:
    """Describe a line of a parsed file.

    Returns:
        The subject.
    """
    link = LinkLine(
        line_id,
        LineKey(owner.account_id, norm.merchant_key),
        line.value_date,
        norm.description_norm,
        TxnType(norm.txn_type),
        line.amount_minor,
        FxTrace(line.original_currency),
    )
    return Subject(link, owner)


def of_rows(owner: Owner, rows: Sequence[ImportRow]) -> list[tuple[ImportRow, Subject]]:
    """Describe the stored rows that have a complete document.

    Returns:
        Each usable row with its subject, in the order of the rows.
    """
    found = ((row, _of_row(owner, row)) for row in rows)
    return [(row, subject) for row, subject in found if subject is not None]


def _of_row(owner: Owner, row: ImportRow) -> Subject | None:
    """Describe one stored row.

    Returns:
        The subject, or None when the document is incomplete.
    """
    staged = staged_of(row.parsed)
    if staged is None:
        return None
    try:
        kind = TxnType(staged.txn_type)
    except ValueError:
        return None
    original = row.parsed.get("original_currency")
    link = LinkLine(
        str(row.id),
        LineKey(owner.account_id, staged.merchant),
        staged.booked,
        staged.description,
        kind,
        staged.amount,
        FxTrace(original if isinstance(original, str) else None),
    )
    return Subject(link, owner)
