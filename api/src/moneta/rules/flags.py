"""How a draft would sit against the rules already saved. Nothing is written."""

from moneta_classify.rule_eval import RuleResult, RuleTrace
from moneta_contracts.rule_actions import ClassifyAction


def shadowed(
    result: RuleResult,
    draft_id: str,
    names: dict[str, str],
) -> tuple[dict[str, str] | None, bool]:
    """Name the rule that already decided, and whether the draft would take a later one.

    Returns:
        The earlier decider, and whether a later rule also matched.
    """
    trace = result.trace or ()
    index = _index(trace, draft_id)
    if index is None:
        return None, False
    later = any(item.matched for item in trace[index + 1 :])
    winner = result.decided_by
    if winner is None or winner == draft_id:
        return None, winner == draft_id and later
    return {"id": winner, "name": names.get(winner, "")}, False


def matched_draft(result: RuleResult, draft_id: str) -> bool:
    """Return whether the draft's tree matched.

    Returns:
        True when that rule matched.
    """
    trace = result.trace or ()
    return any(item.rule_id == draft_id and item.matched for item in trace)


def proposed(action: object, amount_minor: int) -> list[dict[str, object]]:
    """The parts a classify draft would write. A split stays with its template.

    Returns:
        One part, or none when the action is not classify.
    """
    if not isinstance(action, ClassifyAction):
        return []
    scope = "" if action.scope_code is None else action.scope_code
    return [
        {
            "scope_code": scope,
            "category_code": action.category_code,
            "subcategory_code": action.subcategory_code,
            "amount_minor": amount_minor,
            "source": "rule",
        }
    ]


def scope_changed(current: list[dict[str, object]], draft: list[dict[str, object]]) -> bool:
    """Return whether the set of scope codes would change.

    Returns:
        True when the scopes differ.
    """
    return _codes(current, "scope_code") != _codes(draft, "scope_code")


def differs(current: list[dict[str, object]], draft: list[dict[str, object]]) -> bool:
    """Return whether scope or category codes would change.

    Returns:
        True when either set differs.
    """
    if _codes(current, "scope_code") != _codes(draft, "scope_code"):
        return True
    return _codes(current, "category_code") != _codes(draft, "category_code")


def _index(trace: tuple[RuleTrace, ...], draft_id: str) -> int | None:
    """Find the draft in the trace.

    Returns:
        The index, or None.
    """
    for index, item in enumerate(trace):
        if item.rule_id == draft_id:
            return index
    return None


def _codes(parts: list[dict[str, object]], key: str) -> set[str]:
    """Collect one string field.

    Returns:
        The values that are strings.
    """
    found: set[str] = set()
    for part in parts:
        value = part.get(key)
        if isinstance(value, str):
            found.add(value)
    return found
