"""Resolve the codes on an allocation draft."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Category, Scope, Subcategory, Tag
from moneta_contracts.api import AllocationDraft


@dataclass(frozen=True)
class _Extra:
    """The note and the beneficiary, kept off the main part."""

    note: str | None
    beneficiary_id: UUID | None


@dataclass(frozen=True)
class Resolved:
    """One part after its codes have been resolved."""

    amount: int
    scope_id: UUID
    category_id: UUID
    subcategory_id: UUID | None
    source: str
    tags: tuple[UUID, ...]
    extra: _Extra


def resolve(db: DbSession, drafts: list[AllocationDraft]) -> list[Resolved] | str:
    """Resolve every draft, or return the first refusal code.

    Returns:
        The parts, or a problem code.
    """
    built: list[Resolved] = []
    for draft in drafts:
        part = _one(db, draft)
        if isinstance(part, str):
            return part
        built.append(part)
    return built


def _one(db: DbSession, draft: AllocationDraft) -> Resolved | str:
    """Resolve one draft.

    Returns:
        The part, or a problem code.
    """
    scope = scope_id(db, draft.scope_code)
    if scope is None:
        return "scope_required"
    category = category_id(db, draft.category_code)
    if category is None:
        return "invalid_body"
    return _rest(db, draft, scope, category)


def _rest(db: DbSession, draft: AllocationDraft, scope: UUID, category: UUID) -> Resolved | str:
    """Resolve the subcategory and the tags.

    Returns:
        The part, or a problem code.
    """
    sub, code = subcategory_of(db, category, draft.subcategory_code)
    if code is not None:
        return code
    tags = tag_ids(db, list(draft.tags))
    if tags is None:
        return "invalid_body"
    extra = _Extra(draft.note, draft.beneficiary_id)
    return Resolved(
        draft.amount_minor, scope, category, sub, draft.source.value, tuple(tags), extra
    )


def scope_id(db: DbSession, code: str) -> UUID | None:
    """Resolve a scope code.

    Returns:
        The id, or None.
    """
    return db.scalars(select(Scope.id).where(Scope.code == code)).first()


def category_id(db: DbSession, code: str) -> UUID | None:
    """Resolve a category code.

    Returns:
        The id, or None.
    """
    return db.scalars(select(Category.id).where(Category.code == code)).first()


def subcategory_of(
    db: DbSession, category: UUID, code: str | None
) -> tuple[UUID | None, str | None]:
    """Resolve a subcategory inside one category.

    Returns:
        The id and None, or None and `invalid_body`.
    """
    if code is None:
        return None, None
    stmt = select(Subcategory.id).where(
        Subcategory.category_id == category,
        Subcategory.code == code,
    )
    found = db.scalars(stmt).first()
    if found is None:
        return None, "invalid_body"
    return found, None


def tag_ids(db: DbSession, names: list[str]) -> list[UUID] | None:
    """Resolve tag names. A repeated name is kept once.

    Returns:
        The ids, or None when a name is unknown.
    """
    wanted = list(dict.fromkeys(names))
    if not wanted:
        return []
    rows = db.execute(select(Tag.name, Tag.id).where(Tag.name.in_(wanted)))
    found = dict(rows.all())
    if any(name not in found for name in wanted):
        return None
    return [found[name] for name in wanted]
