"""Snapshots of registered parts. A snapshot does not change the line."""

from hashlib import sha256
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Allocation, Category, Scope, Subcategory
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource

_SOURCES = {
    "rule": AllocationSource.RULE,
    "history": AllocationSource.HISTORY,
    "model": AllocationSource.MODEL,
    "manual": AllocationSource.MANUAL,
    "legacy": AllocationSource.LEGACY,
    "inherited": AllocationSource.INHERITED,
    "template": AllocationSource.TEMPLATE,
}


def snapshot(db: DbSession, txn_id: UUID) -> list[dict[str, object]]:
    """Copy the parts of one registered line.

    Returns:
        One object per part, in position order.
    """
    scopes = {row.id: row.code for row in db.scalars(select(Scope))}
    labels = {row.id: row.code for row in db.scalars(select(Category))}
    subs = {row.id: row.code for row in db.scalars(select(Subcategory))}
    stmt = select(Allocation).where(Allocation.txn_id == txn_id).order_by(Allocation.position)
    return [_snap(row, scopes, labels, subs) for row in db.scalars(stmt)]


def same(before: list[dict[str, object]], after: list[dict[str, object]]) -> bool:
    """Return whether two snapshots name the same scopes, labels, and amounts."""
    return _signature(before) == _signature(after)


def scope_change(before: list[dict[str, object]], after: list[dict[str, object]]) -> bool:
    """Return whether the set of scope codes differs."""
    return _column(before, "scope_code") != _column(after, "scope_code")


def fingerprint(rows: list[tuple[str, list[dict[str, object]]]]) -> bytes:
    """Hash allocation identity so a later edit no longer matches the preview.

    Returns:
        The sha256 digest.
    """
    lines = [f"{txn_id}|{_bits(parts)}" for txn_id, parts in sorted(rows)]
    return sha256("\n".join(lines).encode()).digest()


def draft_of(part: dict[str, object]) -> AllocationDraft:
    """Build a draft from a stored part.

    Returns:
        The draft. An unknown source falls back to the model source.
    """
    return AllocationDraft(
        scope_code=text_of(part, "scope_code"),
        category_code=text_of(part, "category_code"),
        subcategory_code=_sub(part),
        amount_minor=amount_of(part),
        source=source_of(part),
        tags=[],
    )


def parts_of(doc: dict[str, object]) -> list[dict[str, object]]:
    """Read the part list stored on a preview item.

    Returns:
        The objects. A missing list is empty.
    """
    raw = doc.get("parts")
    if not isinstance(raw, list):
        return []
    found: list[dict[str, object]] = []
    for item in raw:
        if isinstance(item, dict):
            found.append(item)
    return found


def text_of(part: dict[str, object], key: str) -> str:
    """Read a string field.

    Returns:
        The text, or an empty string.
    """
    value = part.get(key)
    if isinstance(value, str):
        return value
    return ""


def amount_of(part: dict[str, object]) -> int:
    """Read an amount.

    Returns:
        The amount, or zero when the field is absent.
    """
    value = part.get("amount_minor")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return 0


def source_of(part: dict[str, object]) -> AllocationSource:
    """Read the allocation source.

    Returns:
        The source, or model when the field is absent.
    """
    value = part.get("source")
    if isinstance(value, str):
        return _SOURCES.get(value, AllocationSource.MODEL)
    return AllocationSource.MODEL


def _snap(
    row: Allocation,
    scopes: dict[UUID, str],
    labels: dict[UUID, str],
    subs: dict[UUID, str],
) -> dict[str, object]:
    """Copy one part.

    Returns:
        The stored object.
    """
    item: dict[str, object] = {}
    item["id"] = str(row.id)
    item["amount_minor"] = row.amount_minor
    item["scope_code"] = scopes.get(row.scope_id, "")
    item["category_code"] = labels.get(row.category_id, "")
    item["source"] = row.source
    item["subcategory_code"] = _label(row.subcategory_id, subs)
    return item


def _label(sub_id: UUID | None, subs: dict[UUID, str]) -> str:
    """Return a subcategory code.

    Returns:
        The code, or an empty string.
    """
    if sub_id is None:
        return ""
    return subs.get(sub_id, "")


def _sub(part: dict[str, object]) -> str | None:
    """Return a subcategory code, or None when the part has none."""
    value = text_of(part, "subcategory_code")
    if value:
        return value
    return None


def _signature(parts: list[dict[str, object]]) -> tuple[tuple[str, str, str, int], ...]:
    """Collapse parts to comparable tuples.

    Returns:
        The sorted tuples.
    """
    return tuple(sorted(_quad(part) for part in parts))


def _quad(part: dict[str, object]) -> tuple[str, str, str, int]:
    """Return the fields that decide whether a line changed.

    Returns:
        Scope, category, subcategory, and amount.
    """
    return (
        text_of(part, "scope_code"),
        text_of(part, "category_code"),
        text_of(part, "subcategory_code"),
        amount_of(part),
    )


def _column(parts: list[dict[str, object]], key: str) -> tuple[str, ...]:
    """Collect one string column.

    Returns:
        The sorted values.
    """
    return tuple(sorted(text_of(part, key) for part in parts))


def _bits(parts: list[dict[str, object]]) -> str:
    """Render the identity of each part.

    Returns:
        A stable string.
    """
    return ",".join(sorted(_identity(part) for part in parts))


def _identity(part: dict[str, object]) -> str:
    """Render one part's id, amount, scope, and category.

    Returns:
        A stable string.
    """
    amount = amount_of(part)
    scope = text_of(part, "scope_code")
    category = text_of(part, "category_code")
    return f"{text_of(part, 'id')}:{amount}:{scope}:{category}"
