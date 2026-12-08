"""JSON for a rule. Stats and lint codes are summary fields."""

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Rule, RuleLint, RuleStat, Setting
from moneta.rules.record import snapshot


def ruleset_version(db: DbSession) -> int:
    """Read the current ruleset version.

    Returns:
        The integer, or zero when the setting is not a number.
    """
    row = db.get(Setting, "ruleset_version")
    if row is None:
        return 0
    db.refresh(row)
    return _whole(row.value)


def lock_ruleset(db: DbSession) -> int:
    """Lock the ruleset row so two edits cannot pass each other.

    Returns:
        The version seen before this transaction writes.
    """
    stmt = select(Setting).where(Setting.key == "ruleset_version").with_for_update()
    row = db.scalars(stmt).one()
    return _whole(row.value)


def view(db: DbSession, rule: Rule) -> dict[str, object]:
    """Copy one rule, its counters, and the current ruleset version.

    Returns:
        The rule JSON.
    """
    stat = db.get(RuleStat, rule.id)
    return _body(rule, stat, _lints(db, rule), ruleset_version(db))


def page_views(db: DbSession, rules: list[Rule]) -> list[dict[str, object]]:
    """Copy a page of rules.

    Returns:
        The rule JSON objects.
    """
    version = ruleset_version(db)
    stats = _stats(db, [rule.id for rule in rules])
    lints = _lint_map(db, [rule.id for rule in rules])
    return [_body(rule, stats.get(rule.id), lints.get(rule.id, []), version) for rule in rules]


def _body(
    rule: Rule,
    stat: RuleStat | None,
    lints: list[str],
    version: int,
) -> dict[str, object]:
    """Copy one rule.

    Returns:
        The rule JSON.
    """
    body = snapshot(rule)
    body["id"] = str(rule.id)
    body["version"] = rule.version
    body["ruleset_version"] = version
    body["stats"] = _counters(stat)
    body["lint_codes"] = lints
    return body


def _counters(stat: RuleStat | None) -> dict[str, object]:
    """Copy the counters. A missing row is zero.

    Returns:
        The stats object.
    """
    hits_total = 0 if stat is None else stat.hits_total
    hits_30d = 0 if stat is None else stat.hits_30d
    overridden = 0 if stat is None else stat.overridden_total
    return {"hits_total": hits_total, "hits_30d": hits_30d, "overridden_total": overridden}


def _stats(db: DbSession, ids: list[object]) -> dict[object, RuleStat]:
    """Load counters for a page.

    Returns:
        Stats keyed by rule id.
    """
    if not ids:
        return {}
    rows = db.scalars(select(RuleStat).where(RuleStat.rule_id.in_(ids)))
    return {row.rule_id: row for row in rows}


def _lint_map(db: DbSession, ids: list[object]) -> dict[object, list[str]]:
    """Load lint codes for a page.

    Returns:
        Codes keyed by rule id.
    """
    found: dict[object, list[str]] = {}
    if not ids:
        return found
    rows = db.scalars(select(RuleLint).where(RuleLint.rule_id.in_(ids)))
    for row in rows:
        found.setdefault(row.rule_id, []).append(row.code)
    return found


def _lints(db: DbSession, rule: Rule) -> list[str]:
    """Lint codes stored for one rule.

    Returns:
        The codes.
    """
    stmt = select(RuleLint.code).where(RuleLint.rule_id == rule.id)
    return list(db.scalars(stmt))


def _whole(value: object) -> int:
    """Read the ruleset counter.

    Returns:
        The integer, or zero.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value
