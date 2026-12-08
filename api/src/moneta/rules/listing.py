"""List rules. The cursor follows id. Priority is a field on each item."""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.sql import Select

from moneta.models import Rule, RuleLint

_ORIGINS = frozenset({"manual", "from_transaction", "suggestion", "imported"})
_BAD = object()


@dataclass(frozen=True)
class RuleFilter:
    """The filters a rule list accepts."""

    q: str | None
    group_id: UUID | None
    enabled: bool | None
    archived: bool
    lint_code: str | None
    origin: str | None


def from_query(params: Mapping[str, str]) -> RuleFilter | None:
    """Read the list filters. None means a boolean was not true or false.

    Returns:
        The filter, or None when a boolean is invalid.
    """
    enabled = _bool(params, "enabled")
    archived = _bool(params, "archived")
    if enabled is _BAD or archived is _BAD:
        return None
    group = _uuid(params.get("group_id"))
    if "group_id" in params and group is None:
        return None
    return RuleFilter(
        params.get("q"),
        group,
        None if enabled is None else bool(enabled),
        archived is True,
        params.get("lint_code"),
        params.get("origin"),
    )


def origin_ok(origin: str | None) -> bool:
    """Return whether the origin filter is empty or one of the stored values."""
    return origin is None or origin in _ORIGINS


def query(db: DbSession, parsed: UUID | None, limit: int, chosen: RuleFilter) -> list[Rule]:
    """Return one extra rule so the page can name its cursor.

    Returns:
        The rules.
    """
    stmt = _narrow(select(Rule), chosen)
    if parsed is not None:
        stmt = stmt.where(Rule.id > parsed)
    return list(db.scalars(stmt.order_by(Rule.id).limit(limit + 1)))


def _narrow(stmt: Select[tuple[Rule]], chosen: RuleFilter) -> Select[tuple[Rule]]:
    """Apply the equality filters.

    Returns:
        The statement.
    """
    if chosen.archived:
        stmt = stmt.where(Rule.archived_at.is_not(None))
    else:
        stmt = stmt.where(Rule.archived_at.is_(None))
    if chosen.group_id is not None:
        stmt = stmt.where(Rule.group_id == chosen.group_id)
    if chosen.enabled is not None:
        stmt = stmt.where(Rule.enabled.is_(chosen.enabled))
    if chosen.origin is not None:
        stmt = stmt.where(Rule.origin == chosen.origin)
    return _search(stmt, chosen)


def _search(stmt: Select[tuple[Rule]], chosen: RuleFilter) -> Select[tuple[Rule]]:
    """Apply the text and lint filters.

    Returns:
        The statement.
    """
    if chosen.lint_code is not None:
        codes = select(RuleLint.rule_id).where(RuleLint.code == chosen.lint_code)
        stmt = stmt.where(Rule.id.in_(codes))
    if chosen.q:
        needle = _like(chosen.q)
        stmt = stmt.where(
            or_(
                Rule.name.ilike(needle, escape="\\"),
                cast(Rule.match, String).ilike(needle, escape="\\"),
            )
        )
    return stmt


def _bool(params: Mapping[str, str], name: str) -> bool | None | object:
    """Read an optional boolean.

    Returns:
        The boolean, None when absent, or `_BAD` when the text is neither.
    """
    if name not in params:
        return None
    raw = params[name]
    if raw == "true":
        return True
    if raw == "false":
        return False
    return _BAD


def _uuid(raw: str | None) -> UUID | None:
    """Read an optional UUID.

    Returns:
        The id, or None.
    """
    if raw is None:
        return None
    try:
        return UUID(raw)
    except ValueError:
        return None


def _like(text: str) -> str:
    """Escape a search and wrap it for ILIKE.

    Returns:
        The pattern.
    """
    cleaned = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{cleaned}%"
