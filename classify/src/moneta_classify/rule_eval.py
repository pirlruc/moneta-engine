"""Compile and evaluate rules. A match proposes a category. It does not register a line."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from moneta_classify.rule_compile import compile_tree
from moneta_classify.rule_line import RuleLine
from moneta_classify.rule_nodes import Node, match_node
from moneta_contracts.rule_actions import ClassifyAction, SplitAction, TagAction
from moneta_contracts.rules import parse_match

Action = ClassifyAction | SplitAction | TagAction


@dataclass(frozen=True)
class SourceRule:
    """One active or inactive rule. Inactive rules are left out of the ruleset."""

    rule_id: str
    priority: int
    action: Action
    match: Mapping[str, object]
    version: int = 1
    active: bool = True


@dataclass(frozen=True)
class CompiledRule:
    """A rule whose tree is already compiled."""

    rule_id: str
    version: int
    action: Action
    node: Node


@dataclass(frozen=True)
class CompiledRuleset:
    """Rules in ascending priority. Equal priorities keep input order."""

    rules: tuple[CompiledRule, ...]


@dataclass(frozen=True)
class RuleTrace:
    """Whether one rule matched, and the leaves that failed."""

    rule_id: str
    matched: bool
    failed: tuple[str, ...]


@dataclass(frozen=True)
class RuleResult:
    """The proposal. `trace` is present only when an explanation was requested."""

    decided_by: str | None
    version: int | None
    action: ClassifyAction | SplitAction | None
    tag_rules: tuple[str, ...]
    tags: tuple[str, ...]
    trace: tuple[RuleTrace, ...] | None


class _State:
    """Mutable decision while walking one line."""

    def __init__(self) -> None:
        self.decided: CompiledRule | None = None
        self.tag_ids: list[str] = []
        self.tags: list[str] = []
        self.traces: list[RuleTrace] = []


def compile_ruleset(rules: Sequence[SourceRule]) -> CompiledRuleset:
    """Validate and compile the active rules, earliest priority first.

    Returns:
        The ruleset. An invalid tree or regex fails the contract. Nothing is registered.
    """
    ordered = sorted(enumerate(rules), key=lambda item: (item[1].priority, item[0]))
    compiled = [_compile(rule) for _index, rule in ordered if rule.active]
    return CompiledRuleset(tuple(compiled))


def evaluate(ruleset: CompiledRuleset, line: RuleLine, *, explain: bool = False) -> RuleResult:
    """Apply the ruleset. The first classify or split wins. Tag rules always add tags.

    Returns:
        The proposal. The trace is omitted unless `explain` is set.
    """
    state = _State()
    for rule in ruleset.rules:
        failed = match_node(rule.node, line)
        _note(state, rule, failed, explain=explain)
    return _result(state, explain)


def _compile(rule: SourceRule) -> CompiledRule:
    """Validate one tree and compile it.

    Returns:
        The compiled rule.
    """
    parse_match(rule.match)
    return CompiledRule(rule.rule_id, rule.version, rule.action, compile_tree(rule.match, "/match"))


def _note(state: _State, rule: CompiledRule, failed: tuple[str, ...], *, explain: bool) -> None:
    """Record a trace row and absorb a match."""
    matched = not failed
    if explain:
        state.traces.append(RuleTrace(rule.rule_id, matched, failed))
    if matched:
        _absorb(state, rule)


def _absorb(state: _State, rule: CompiledRule) -> None:
    """Keep the first decision and every matching tag rule."""
    action = rule.action
    if isinstance(action, TagAction):
        state.tag_ids.append(rule.rule_id)
        _extend(state.tags, action.tags)
        return
    if state.decided is not None:
        return
    state.decided = rule
    if isinstance(action, ClassifyAction):
        _extend(state.tags, action.tags)


def _extend(tags: list[str], more: list[str]) -> None:
    """Append tags that are not already present."""
    for item in more:
        if item not in tags:
            tags.append(item)


def _decision(rule: CompiledRule | None) -> ClassifyAction | SplitAction | None:
    """Return the deciding action.

    Returns:
        The classify or split action, or None when nothing decided.
    """
    if rule is not None and isinstance(rule.action, ClassifyAction | SplitAction):
        return rule.action
    return None


def _result(state: _State, explain: bool) -> RuleResult:
    """Freeze the decision.

    Returns:
        The proposal.
    """
    decided = state.decided
    action = _decision(decided)
    trace = tuple(state.traces) if explain else None
    return RuleResult(
        None if decided is None else decided.rule_id,
        None if decided is None else decided.version,
        action,
        tuple(state.tag_ids),
        tuple(state.tags),
        trace,
    )
