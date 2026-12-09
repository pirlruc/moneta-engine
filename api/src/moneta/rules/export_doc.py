"""A portable copy of the ruleset. Merchant names in it are personal data."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, MerchantAlias, Rule, RuleGroup, SplitTemplate
from moneta.rules.names import swap_accounts
from moneta.templates.dump import part_json, stored_parts


def export_document(db: DbSession, now: datetime) -> dict[str, object]:
    """Copy groups, active rules, templates, and aliases.

    Returns:
        The document. Ids and timestamps are omitted so another install can read it.
    """
    names = _account_names(db)
    return {
        "format": "moneta-rules",
        "schema_version": 1,
        "exported_at": now.isoformat(),
        "groups": [_group(row) for row in db.scalars(select(RuleGroup).order_by(RuleGroup.name))],
        "rules": [_rule(db, row, names) for row in _rules(db)],
        "split_templates": [_template(row) for row in db.scalars(select(SplitTemplate))],
        "merchant_aliases": [_alias(row) for row in db.scalars(select(MerchantAlias))],
    }


def _account_names(db: DbSession) -> dict[str, str]:
    """Map an account id to its display name.

    Returns:
        The names.
    """
    found: dict[str, str] = {}
    for row in db.scalars(select(Account)):
        found[str(row.id)] = row.name
    return found


def _rules(db: DbSession) -> list[Rule]:
    """Active rules. An archived rule stays on this install.

    Returns:
        The rules, by priority.
    """
    stmt = select(Rule).where(Rule.archived_at.is_(None)).order_by(Rule.priority)
    return list(db.scalars(stmt))


def _group(row: RuleGroup) -> dict[str, object]:
    """One group.

    Returns:
        The portable group.
    """
    return {
        "name": row.name,
        "description": row.description,
        "sort": row.sort,
        "enabled": row.enabled,
    }


def _rule(db: DbSession, row: Rule, names: dict[str, str]) -> dict[str, object]:
    """One rule. An account condition uses the display name.

    Returns:
        The portable rule.
    """
    return {
        "name": row.name,
        "description": row.description,
        "group": _group_name(db, row),
        "priority": row.priority,
        "enabled": row.enabled,
        "match": swap_accounts(row.match, names),
        "action": row.action,
    }


def _group_name(db: DbSession, row: Rule) -> str | None:
    """The group's name.

    Returns:
        The name, or None.
    """
    if row.group_id is None:
        return None
    group = db.get(RuleGroup, row.group_id)
    if group is None:
        return None
    return group.name


def _template(row: SplitTemplate) -> dict[str, object]:
    """One template.

    Returns:
        The name and the parts that still parse.
    """
    parts = stored_parts(list(row.parts))
    copied = [] if parts is None else [part_json(part) for part in parts]
    return {"name": row.name, "parts": copied}


def _alias(row: MerchantAlias) -> dict[str, object]:
    """One alias.

    Returns:
        The pattern and the canonical name.
    """
    return {
        "pattern": row.pattern,
        "is_regex": row.is_regex,
        "canonical": row.canonical,
        "priority": row.priority,
    }
