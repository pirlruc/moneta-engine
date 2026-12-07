"""Empirical diagnostics over lines the caller already confirmed."""

from datetime import date

from moneta_classify.rule_eval import CompiledRule, CompiledRuleset, evaluate
from moneta_classify.rule_facts import LintFacts, LintFinding, ObservedLine
from moneta_classify.rule_nodes import match_node
from moneta_classify.rule_outcome import action_key, action_refs

_AGE_DAYS = 30
_MIN_HITS = 5
_OVERRIDE_PARTS = 5
_BROAD_TIMES = 10


class _Tally:
    """Match counts for one pass over the 24-month window."""

    def __init__(self) -> None:
        self.matched: dict[str, int] = {}
        self.lost: dict[str, int] = {}
        self.conflict: dict[str, str] = {}


def lint_rules(
    ruleset: CompiledRuleset,
    lines: tuple[ObservedLine, ...] | list[ObservedLine],
    facts: LintFacts,
) -> tuple[LintFinding, ...]:
    """Return one finding per code that the confirmed lines support.

    Returns:
        Findings in rule order. A finding does not change or register a line.
    """
    recent = tuple(item for item in lines if item.line.value_date >= facts.window.since_24)
    found = _coverage(ruleset, recent)
    found.extend(_never(ruleset, lines, facts))
    found.extend(_overrides(ruleset, facts))
    found.extend(_stale(ruleset, facts.archived))
    return tuple(found)


def _coverage(ruleset: CompiledRuleset, lines: tuple[ObservedLine, ...]) -> list[LintFinding]:
    """Unreachable, conflicting, and overly broad rules in the 24-month window.

    Returns:
        The findings from matches.
    """
    tally = _Tally()
    for item in lines:
        winner = evaluate(ruleset, item.line).decided_by
        winner_key = _key_of(ruleset, winner)
        for rule in ruleset.rules:
            if not _holds(rule, item):
                continue
            _record(rule, winner, winner_key, tally)
    return _emit(ruleset, tally, len(lines))


def _holds(rule: CompiledRule, item: ObservedLine) -> bool:
    """Return whether the rule's tree matches the line."""
    return not match_node(rule.node, item.line)


def _record(
    rule: CompiledRule,
    winner: str | None,
    winner_key: str | None,
    tally: _Tally,
) -> None:
    """Count a match and remember the first higher rule with a different outcome."""
    tally.matched[rule.rule_id] = tally.matched.get(rule.rule_id, 0) + 1
    if winner == rule.rule_id:
        return
    tally.lost[rule.rule_id] = tally.lost.get(rule.rule_id, 0) + 1
    own = action_key(rule.action)
    if winner is None or winner_key is None or own is None or winner_key == own:
        return
    tally.conflict.setdefault(rule.rule_id, winner)


def _emit(ruleset: CompiledRuleset, tally: _Tally, total: int) -> list[LintFinding]:
    """Turn the tallies into findings.

    Returns:
        Unreachable, conflict, and broad-match findings.
    """
    found: list[LintFinding] = []
    for rule in ruleset.rules:
        count = tally.matched.get(rule.rule_id, 0)
        other = tally.conflict.get(rule.rule_id)
        _emit_shadow(found, rule, count, tally.lost.get(rule.rule_id, 0), other)
        if total and count * _BROAD_TIMES > total:
            found.append(LintFinding("broad_match", rule.rule_id, ()))
    return found


def _emit_shadow(
    found: list[LintFinding],
    rule: CompiledRule,
    count: int,
    lost_count: int,
    other: str | None,
) -> None:
    """Record a shadow only for a rule that would have decided the line."""
    if action_key(rule.action) is None:
        return
    if 1 <= count == lost_count:
        found.append(LintFinding("unreachable", rule.rule_id, ()))
    if other is not None:
        found.append(LintFinding("conflict", rule.rule_id, (other,)))


def _key_of(ruleset: CompiledRuleset, rule_id: str | None) -> str | None:
    """Return the winner's outcome key.

    Returns:
        The key, or none when no rule decided the line.
    """
    if rule_id is None:
        return None
    for rule in ruleset.rules:
        if rule.rule_id == rule_id:
            return action_key(rule.action)
    return None


def _never(
    ruleset: CompiledRuleset,
    lines: tuple[ObservedLine, ...] | list[ObservedLine],
    facts: LintFacts,
) -> list[LintFinding]:
    """A rule older than 30 days with no match in 12 months.

    Returns:
        The never-matched findings.
    """
    found: list[LintFinding] = []
    for rule in ruleset.rules:
        created = facts.created_on.get(rule.rule_id)
        if created is None or (facts.window.as_of - created).days <= _AGE_DAYS:
            continue
        if _matched_since(rule, lines, facts.window.since_12):
            continue
        found.append(LintFinding("never_matched", rule.rule_id, ()))
    return found


def _matched_since(
    rule: CompiledRule,
    lines: tuple[ObservedLine, ...] | list[ObservedLine],
    since: date,
) -> bool:
    """Return whether any line on or after `since` matches."""
    return any(item.line.value_date >= since and _holds(rule, item) for item in lines)


def _overrides(ruleset: CompiledRuleset, facts: LintFacts) -> list[LintFinding]:
    """At least five hits and at least one fifth of them changed by a person.

    Returns:
        The high-override findings.
    """
    found: list[LintFinding] = []
    for rule in ruleset.rules:
        hits = facts.hits.get(rule.rule_id, 0)
        changed = facts.overridden.get(rule.rule_id, 0)
        if _MIN_HITS <= hits <= changed * _OVERRIDE_PARTS:
            found.append(LintFinding("high_override", rule.rule_id, ()))
    return found


def _stale(ruleset: CompiledRuleset, archived: frozenset[str]) -> list[LintFinding]:
    """An action that names an archived code.

    Returns:
        The stale-reference findings.
    """
    found: list[LintFinding] = []
    for rule in ruleset.rules:
        named = tuple(ref for ref in action_refs(rule.action) if ref in archived)
        if named:
            found.append(LintFinding("stale_reference", rule.rule_id, named))
    return found
