"""Active rules compiled for a proposal. Compiling does not register a line."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Rule, RuleGroup
from moneta.rules.check import parsed_action
from moneta_classify.rule_eval import CompiledRuleset, SourceRule, compile_ruleset


def compile_active(db: DbSession, extra: SourceRule | None = None) -> CompiledRuleset:
    """Compile enabled rules whose group is also enabled.

    Returns:
        The ruleset. An invalid stored pattern fails the contract.
    """
    sources = _sources(db)
    if extra is not None:
        sources.append(extra)
    return compile_ruleset(sources)


def rule_names(db: DbSession) -> dict[str, str]:
    """Map each rule id to its name.

    Returns:
        The names, including archived rules.
    """
    found: dict[str, str] = {}
    for rule_id, name in db.execute(select(Rule.id, Rule.name)):
        found[str(rule_id)] = str(name)
    return found


def _sources(db: DbSession) -> list[SourceRule]:
    """Load the rules evaluation will see.

    Returns:
        Active rules, earliest priority first left to the compiler.
    """
    groups: dict[UUID, bool] = {row.id: row.enabled for row in db.scalars(select(RuleGroup))}
    found: list[SourceRule] = []
    stmt = select(Rule).where(Rule.archived_at.is_(None), Rule.enabled.is_(True))
    for row in db.scalars(stmt):
        built = _one(row, groups)
        if built is not None:
            found.append(built)
    return found


def _one(row: Rule, groups: dict[UUID, bool]) -> SourceRule | None:
    """Skip a rule whose group is off or whose action does not parse.

    Returns:
        The source, or None.
    """
    if row.group_id is not None and not groups.get(row.group_id, False):
        return None
    if row.priority is None:
        return None
    action = parsed_action(row.action)
    if action is None:
        return None
    return SourceRule(str(row.id), row.priority, action, row.match, row.version, True)
