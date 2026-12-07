"""Proposals from confirmed history. Saving a proposal is a separate step."""

from moneta_classify.rule_eval import CompiledRuleset, evaluate
from moneta_classify.rule_facts import ObservedLine, SuggestFacts, Suggestion

_MIN_SUPPORT = 5
_MIN_SHARE_BP = 9500


def suggest_rules(
    ruleset: CompiledRuleset,
    lines: tuple[ObservedLine, ...] | list[ObservedLine],
    facts: SuggestFacts,
) -> tuple[Suggestion, ...]:
    """Propose a merchant and sign whose confirmed lines share one allocation shape.

    Returns:
        Suggestions in merchant order. A suggestion does not create or register a rule.
    """
    found: list[Suggestion] = []
    for key, bucket in _buckets(lines, facts).items():
        if _skipped(key, facts) or _ruled(ruleset, bucket):
            continue
        pick = _dominant(key, bucket)
        if pick is not None:
            found.append(pick)
    return tuple(found)


def _buckets(
    lines: tuple[ObservedLine, ...] | list[ObservedLine],
    facts: SuggestFacts,
) -> dict[tuple[str, str], list[ObservedLine]]:
    """Group lines in the window by merchant and sign.

    Returns:
        The groups, in sorted key order.
    """
    grouped: dict[tuple[str, str], list[ObservedLine]] = {}
    for item in lines:
        if item.line.value_date < facts.since:
            continue
        key = (item.line.text.merchant_key, item.line.sign)
        grouped.setdefault(key, []).append(item)
    return dict(sorted(grouped.items()))


def _skipped(key: tuple[str, str], facts: SuggestFacts) -> bool:
    """Return whether the person dismissed the pair or the snooze is still open."""
    until = facts.snoozed.get(key)
    return key in facts.dismissed or (until is not None and facts.as_of < until)


def _ruled(ruleset: CompiledRuleset, bucket: list[ObservedLine]) -> bool:
    """Return whether an active classify or split rule already decides a line."""
    return any(evaluate(ruleset, item.line).decided_by is not None for item in bucket)


def _dominant(key: tuple[str, str], bucket: list[ObservedLine]) -> Suggestion | None:
    """Return the shared shape when support and share both clear the floor.

    Returns:
        The suggestion, or none when fewer than five lines share it or the share is under 95%.
    """
    counts: dict[str, int] = {}
    for item in bucket:
        counts[item.structure_key] = counts.get(item.structure_key, 0) + 1
    total = sum(counts.values())
    if total < _MIN_SUPPORT:
        return None
    structure = max(counts, key=lambda name: counts[name])
    support = counts[structure]
    share = support * 10000 // total
    if share < _MIN_SHARE_BP:
        return None
    return Suggestion(key[0], key[1], structure, support, share)
