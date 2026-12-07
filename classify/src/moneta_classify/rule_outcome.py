"""Identity of a proposed action. A key is not a registered allocation."""

from moneta_contracts.rule_actions import ClassifyAction, SplitAction, TagAction

Action = ClassifyAction | SplitAction | TagAction


def action_key(action: Action) -> str | None:
    """Return the decisive outcome, or none for a tag rule.

    Returns:
        A stable key. Two keys differ when the category or the template differs.
    """
    if isinstance(action, ClassifyAction):
        scope = action.scope_code or ""
        sub = action.subcategory_code or ""
        return f"classify:{scope}:{action.category_code}:{sub}"
    if isinstance(action, SplitAction):
        return f"split:{action.template_id}"
    return None


def action_refs(action: Action) -> tuple[str, ...]:
    """Return taxonomy codes and template ids the action names.

    Returns:
        The references. An absent scope or subcategory is omitted.
    """
    if isinstance(action, ClassifyAction):
        return _classify_refs(action)
    if isinstance(action, SplitAction):
        return (str(action.template_id),)
    return tuple(action.tags)


def _classify_refs(action: ClassifyAction) -> tuple[str, ...]:
    """Collect the codes a classify action names.

    Returns:
        Category, tags, scope, and subcategory.
    """
    refs = [action.category_code, *action.tags]
    if action.scope_code is not None:
        refs.append(action.scope_code)
    if action.subcategory_code is not None:
        refs.append(action.subcategory_code)
    return tuple(refs)
