"""Bring a portable ruleset in. Preview writes nothing. Apply is one transaction."""

import re
from collections.abc import Callable
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.diagnostics import queue_lint
from moneta.jobs.merchants import queue_recompute
from moneta.jobs.refresh import queue_open_batches
from moneta.ledger.outcome import Outcome
from moneta.models import Account, MerchantAlias, Rule, RuleGroup, SplitTemplate
from moneta.rules.actor import Actor
from moneta.rules.bodies import RuleBody, RulePatch
from moneta.rules.check import checked_action, checked_match
from moneta.rules.document import lock_ruleset
from moneta.rules.names import swap_accounts, unknown_account
from moneta.rules.store import create_rule, update_rule
from moneta.templates.check import ready
from moneta.templates.dump import part_json, stored_parts

_Name = Annotated[str, Field(min_length=1, max_length=120)]
_Taken = Callable[[str], bool]


class PortableGroup(BaseModel):
    """A group folder. The name is the identity across installs."""

    model_config = ConfigDict(extra="forbid")

    sort: int = 0
    name: _Name
    enabled: bool = True
    description: str | None = None


class PortableRule(BaseModel):
    """A rule. Accounts in the match are display names."""

    model_config = ConfigDict(extra="forbid")

    name: _Name
    description: str | None = None
    group: str | None = None
    priority: int | None = None
    enabled: bool = True
    match: dict[str, object]
    action: dict[str, object]


class PortableTemplate(BaseModel):
    """A split template."""

    model_config = ConfigDict(extra="forbid")

    name: _Name
    parts: list[dict[str, object]]


class PortableAlias(BaseModel):
    """A merchant alias. The pattern is the identity."""

    model_config = ConfigDict(extra="forbid")

    pattern: Annotated[str, Field(min_length=1, max_length=200)]
    is_regex: bool = False
    canonical: Annotated[str, Field(min_length=1, max_length=80)]
    priority: int = 0


class PortableDocument(BaseModel):
    """The export document. `exported_at` is informational."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["moneta-rules"]
    schema_version: Literal[1]
    exported_at: str
    groups: list[PortableGroup]
    rules: list[PortableRule]
    split_templates: list[PortableTemplate]
    merchant_aliases: list[PortableAlias]


class ImportBody(BaseModel):
    """How to read a document. Apply commits every accepted row or none."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["preview", "apply"]
    on_name_conflict: Literal["skip", "replace", "rename"]
    document: PortableDocument


def import_document(db: DbSession, actor: Actor, body: ImportBody) -> Outcome:
    """Preview or apply a document.

    Returns:
        The plan. Apply with an error writes nothing.
    """
    if body.mode == "apply":
        lock_ruleset(db)
    errors, summary = _review(db, body)
    if body.mode == "preview" or errors:
        return _report(body.mode, errors, summary)
    code = _commit(db, actor, body)
    if code is not None:
        return Outcome(422, code, {"summary": summary, "errors": []})
    queue_open_batches(db, actor.now)
    queue_lint(db, actor.now)
    queue_recompute(db, actor.now)
    return Outcome(200, None, {"summary": summary, "errors": []})


def _report(mode: str, errors: list[dict[str, object]], summary: dict[str, object]) -> Outcome:
    """A preview, or a refusal that must be rolled back.

    Returns:
        The outcome.
    """
    if mode == "apply":
        return Outcome(422, "rule_invalid", {"summary": summary, "errors": errors})
    return Outcome(200, None, {"summary": summary, "errors": errors})


def _review(db: DbSession, body: ImportBody) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Classify every row and collect errors. Nothing is written.

    Returns:
        The errors and the summary.
    """
    names = _account_ids(db)
    errors: list[dict[str, object]] = []
    summary: dict[str, object] = {}
    summary["groups"] = _groups(db, body, errors)
    summary["templates"] = _templates(db, body, errors)
    summary["aliases"] = _aliases(db, body, errors)
    summary["rules"] = _rules(db, body, names, errors)
    return errors, summary


def _account_ids(db: DbSession) -> dict[str, str]:
    """Map a display name to an account id.

    Returns:
        The ids. A repeated name keeps the latest row.
    """
    found: dict[str, str] = {}
    for row in db.scalars(select(Account)):
        found[row.name] = str(row.id)
    return found


def _groups(
    db: DbSession, body: ImportBody, errors: list[dict[str, object]]
) -> list[dict[str, str]]:
    """Classify groups.

    Returns:
        The planned operation and the name that will be stored.
    """
    planned: set[str] = set()
    found: list[dict[str, str]] = []
    for index, item in enumerate(body.document.groups):
        op, name = _choose(item.name, body.on_name_conflict, _has_group(db), planned)
        found.append({"op": op, "name": name, "source": item.name})
        if op == "rename" and len(name) > 120:
            errors.append(_error(f"/groups/{index}/name", "rule_invalid", "the name is too long"))
    return found


def _templates(
    db: DbSession, body: ImportBody, errors: list[dict[str, object]]
) -> list[dict[str, str]]:
    """Classify templates and reject parts that cannot be stored.

    Returns:
        The plan.
    """
    planned: set[str] = set()
    found: list[dict[str, str]] = []
    for index, item in enumerate(body.document.split_templates):
        op, name = _choose(item.name, body.on_name_conflict, _has_template(db), planned)
        found.append({"op": op, "name": name, "source": item.name})
        _template_errors(db, item, index, errors)
    return found


def _aliases(
    db: DbSession, body: ImportBody, errors: list[dict[str, object]]
) -> list[dict[str, str]]:
    """Classify aliases. A regex that does not compile is an error.

    Returns:
        The plan.
    """
    planned: set[str] = set()
    found: list[dict[str, str]] = []
    for index, item in enumerate(body.document.merchant_aliases):
        op, name = _choose(item.pattern, body.on_name_conflict, _has_alias(db), planned)
        found.append({"op": op, "name": name, "source": item.pattern})
        if item.is_regex and _bad_regex(item.pattern):
            pointer = f"/merchant_aliases/{index}/pattern"
            errors.append(_error(pointer, "invalid_regex", "the pattern is invalid"))
    return found


def _rules(
    db: DbSession,
    body: ImportBody,
    names: dict[str, str],
    errors: list[dict[str, object]],
) -> list[dict[str, str]]:
    """Classify rules and reject a match or an action that will not store.

    Returns:
        The plan.
    """
    planned: set[str] = set()
    found: list[dict[str, str]] = []
    for index, item in enumerate(body.document.rules):
        op, name = _choose(item.name, body.on_name_conflict, _has_rule(db), planned)
        found.append({"op": op, "name": name, "source": item.name})
        _rule_errors(db, item, names, errors, (index, _group_names(body)))
    return found


def _rule_errors(
    db: DbSession,
    item: PortableRule,
    names: dict[str, str],
    errors: list[dict[str, object]],
    context: tuple[int, set[str]],
) -> None:
    """Record match, account, action, and group problems."""
    index, groups = context
    match = swap_accounts(item.match, names)
    _match_errors(match, index, errors)
    missing = unknown_account(match)
    if missing is not None:
        errors.append(_error(f"/rules/{index}/match", "rule_reference_invalid", missing))
    _action_error(db, item.action, index, errors)
    group = item.group
    if group is not None and group not in groups and _group_named(db, group) is None:
        errors.append(_error(f"/rules/{index}/group", "rule_reference_invalid", group))


def _match_errors(match: dict[str, object], index: int, errors: list[dict[str, object]]) -> None:
    """Compile the match."""
    _tree, code, found = checked_match(match)
    if code is None:
        return
    for item in found:
        pointer = f"/rules/{index}/match"
        errors.append(_error(pointer, code, str(item.get("message", ""))))


def _action_error(
    db: DbSession, action: dict[str, object], index: int, errors: list[dict[str, object]]
) -> None:
    """Reject an action whose codes are unknown."""
    _parsed, code = checked_action(db, action)
    if code is not None:
        errors.append(_error(f"/rules/{index}/action", code, "the action is invalid"))


def _template_errors(
    db: DbSession, item: PortableTemplate, index: int, errors: list[dict[str, object]]
) -> None:
    """Reject parts that do not parse or name an unknown code."""
    parts = stored_parts(list(item.parts))
    if parts is None:
        errors.append(
            _error(f"/split_templates/{index}/parts", "rule_invalid", "the parts are invalid")
        )
        return
    code = ready(db, parts)
    if code is not None:
        errors.append(_error(f"/split_templates/{index}/parts", code, "the parts are invalid"))


def _choose(name: str, conflict: str, used: _Taken, planned: set[str]) -> tuple[str, str]:
    """Decide create, skip, replace, or rename.

    Returns:
        The operation and the name that will be stored.
    """

    def taken(candidate: str) -> bool:
        """Return whether this name is already spoken for."""
        return used(candidate) or candidate in planned

    if not taken(name):
        planned.add(name)
        return "create", name
    if conflict == "skip":
        return "skip", name
    if conflict == "replace":
        planned.add(name)
        return "replace", name
    chosen = _spare(name, taken)
    planned.add(chosen)
    return "rename", chosen


def _spare(name: str, taken: _Taken) -> str:
    """A name that is not taken.

    Returns:
        The name with a numeric suffix.
    """
    number = 2
    while taken(f"{name} {number}"):
        number += 1
    return f"{name} {number}"


def _bad_regex(pattern: str) -> bool:
    """Return whether the pattern does not compile."""
    try:
        re.compile(pattern)
    except re.error:
        return True
    return False


def _error(pointer: str, code: str, message: str) -> dict[str, object]:
    """One problem.

    Returns:
        The pointer, the code, and the message.
    """
    return {"pointer": pointer, "code": code, "message": message}


def _has_group(db: DbSession) -> _Taken:
    """A name check for groups.

    Returns:
        The predicate.
    """
    return lambda name: _group_named(db, name) is not None


def _has_rule(db: DbSession) -> _Taken:
    """A name check for rules.

    Returns:
        The predicate.
    """
    return lambda name: _rule_named(db, name) is not None


def _has_template(db: DbSession) -> _Taken:
    """A name check for templates.

    Returns:
        The predicate.
    """
    return lambda name: _template_named(db, name) is not None


def _has_alias(db: DbSession) -> _Taken:
    """A pattern check for aliases.

    Returns:
        The predicate.
    """
    return lambda name: _alias_named(db, name) is not None


def _group_named(db: DbSession, name: str) -> RuleGroup | None:
    """The group with this name.

    Returns:
        The row, or None.
    """
    return db.scalars(select(RuleGroup).where(RuleGroup.name == name)).first()


def _rule_named(db: DbSession, name: str) -> Rule | None:
    """The rule with this name.

    Returns:
        The row, or None.
    """
    return db.scalars(select(Rule).where(Rule.name == name)).first()


def _template_named(db: DbSession, name: str) -> SplitTemplate | None:
    """The template with this name.

    Returns:
        The row, or None.
    """
    return db.scalars(select(SplitTemplate).where(SplitTemplate.name == name)).first()


def _alias_named(db: DbSession, pattern: str) -> MerchantAlias | None:
    """The alias with this pattern.

    Returns:
        The row, or None.
    """
    return db.scalars(select(MerchantAlias).where(MerchantAlias.pattern == pattern)).first()


def _commit(db: DbSession, actor: Actor, body: ImportBody) -> str | None:
    """Write the plan. The caller has already rejected documents with errors.

    Returns:
        A refusal code, or None.
    """
    errors: list[dict[str, object]] = []
    groups = _groups(db, body, errors)
    _write_groups(db, body, groups)
    _write_templates(db, body, _templates(db, body, errors))
    _write_aliases(db, body, _aliases(db, body, errors))
    rules = _rules(db, body, _account_ids(db), errors)
    return _write_rules(db, actor, body, rules, groups)


def _write_groups(db: DbSession, body: ImportBody, plan: list[dict[str, str]]) -> None:
    """Insert or replace groups."""
    for item, step in zip(body.document.groups, plan, strict=True):
        if step["op"] == "skip":
            continue
        if step["op"] == "replace":
            row = _group_named(db, item.name)
            if row is not None:
                row.description = item.description
                row.sort = item.sort
                row.enabled = item.enabled
            continue
        db.add(
            RuleGroup(
                name=step["name"],
                description=item.description,
                sort=item.sort,
                enabled=item.enabled,
            )
        )


def _write_templates(db: DbSession, body: ImportBody, plan: list[dict[str, str]]) -> None:
    """Insert or replace templates."""
    for item, step in zip(body.document.split_templates, plan, strict=True):
        if step["op"] == "skip":
            continue
        parts = stored_parts(list(item.parts))
        copied: list[object] = []
        if parts is not None:
            copied.extend(part_json(part) for part in parts)
        if step["op"] == "replace":
            row = _template_named(db, item.name)
            if row is not None:
                row.parts = copied
            continue
        db.add(SplitTemplate(name=step["name"], parts=copied))


def _write_aliases(db: DbSession, body: ImportBody, plan: list[dict[str, str]]) -> None:
    """Insert or replace aliases."""
    for item, step in zip(body.document.merchant_aliases, plan, strict=True):
        if step["op"] == "skip":
            continue
        if step["op"] == "replace":
            row = _alias_named(db, item.pattern)
            if row is not None:
                row.pattern = step["name"]
                row.is_regex = item.is_regex
                row.canonical = item.canonical
                row.priority = item.priority
            continue
        db.add(
            MerchantAlias(
                pattern=step["name"],
                is_regex=item.is_regex,
                canonical=item.canonical,
                priority=item.priority,
            )
        )


def _write_rules(
    db: DbSession,
    actor: Actor,
    body: ImportBody,
    plan: list[dict[str, str]],
    groups: list[dict[str, str]],
) -> str | None:
    """Insert or replace rules. A new rule is marked imported.

    Returns:
        A refusal code, or None.
    """
    for item, step in zip(body.document.rules, plan, strict=True):
        if step["op"] == "skip":
            continue
        code = _save_rule(db, actor, item, _with_group(step, groups, item.group), _account_ids(db))
        if code is not None:
            return code
    return None


def _save_rule(
    db: DbSession,
    actor: Actor,
    item: PortableRule,
    step: dict[str, str],
    names: dict[str, str],
) -> str | None:
    """Write one rule.

    Returns:
        A refusal code, or None.
    """
    match = swap_accounts(item.match, names)
    group_id = _group_id(db, step.get("group"))
    if step["op"] == "replace":
        return _replace_rule(db, actor, item, match, group_id)
    outcome = create_rule(db, actor, _body(item, step["name"], match, group_id), "imported")
    if outcome.code is None:
        return None
    return outcome.code


def _replace_rule(
    db: DbSession,
    actor: Actor,
    item: PortableRule,
    match: dict[str, object],
    group_id: UUID | None,
) -> str | None:
    """Replace one existing rule.

    Returns:
        A refusal code, or None.
    """
    row = _rule_named(db, item.name)
    if row is None:
        return "not_found"
    patch = RulePatch(
        description=item.description,
        group_id=group_id,
        clear_group=item.group is None,
        match=match,
        action=item.action,
        enabled=item.enabled,
        change_note="import",
    )
    outcome = update_rule(db, actor, row.id, patch, row.version)
    if outcome.code is None:
        return None
    return outcome.code


def _body(
    item: PortableRule, name: str, match: dict[str, object], group_id: UUID | None
) -> RuleBody:
    """A create body. Priority is omitted so the rule is appended.

    Returns:
        The body.
    """
    return RuleBody(
        name=name,
        description=item.description,
        group_id=group_id,
        match=match,
        action=item.action,
        enabled=item.enabled,
    )


def _group_names(body: ImportBody) -> set[str]:
    """Group names this document will create or replace.

    Returns:
        The names.
    """
    return {item.name for item in body.document.groups}


def _with_group(
    step: dict[str, str], groups: list[dict[str, str]], source: str | None
) -> dict[str, str]:
    """Copy the plan step and attach the stored group name.

    Returns:
        The step. A rule without a group omits the key.
    """
    copied = dict(step)
    stored = _stored_group(groups, source)
    if stored is not None:
        copied["group"] = stored
    return copied


def _stored_group(plan: list[dict[str, str]], source: str | None) -> str | None:
    """The name a group will have after rename.

    Returns:
        The stored name, or None when the rule has no group.
    """
    if source is None:
        return None
    for step in plan:
        if step["source"] == source and step["op"] != "skip":
            return step["name"]
    return source


def _group_id(db: DbSession, name: str | None) -> UUID | None:
    """The group id.

    Returns:
        The id, or None.
    """
    if name is None:
        return None
    row = _group_named(db, name)
    if row is None:
        return None
    return row.id
