"""Account ids and display names inside a condition tree."""

from uuid import UUID


def swap_accounts(tree: dict[str, object], names: dict[str, str]) -> dict[str, object]:
    """Replace an account value when it is a key of `names`.

    Returns:
        A copy. Other fields are kept.
    """
    field = tree.get("field")
    copied: dict[str, object] = {}
    for key, value in tree.items():
        copied[key] = _value(key, value, field, names)
    return copied


def unknown_account(tree: dict[str, object]) -> str | None:
    """An account value that is not an id.

    Returns:
        The value, or None when every account value is an id.
    """
    field = tree.get("field")
    value = tree.get("value")
    if field == "account":
        bad = _bad(value)
        if bad is not None:
            return bad
    for key, child in tree.items():
        found = _unknown_child(key, child)
        if found is not None:
            return found
    return None


def _value(key: str, value: object, field: object, names: dict[str, str]) -> object:
    """One field of a node.

    Returns:
        The copied value.
    """
    if key == "value" and field == "account":
        return _renamed(value, names)
    child = _nested(key, value, names)
    if child is not None:
        return child
    return value


def _renamed(value: object, names: dict[str, str]) -> object:
    """Rename one account id or a list of them.

    Returns:
        The mapped value, or the original when it is not a known account.
    """
    if isinstance(value, str):
        return names.get(value, value)
    if isinstance(value, list):
        return [_one(item, names) for item in value]
    return value


def _one(item: object, names: dict[str, str]) -> object:
    """Rename one list entry.

    Returns:
        The mapped string, or the entry.
    """
    if isinstance(item, str):
        return names.get(item, item)
    return item


def _nested(key: str, value: object, names: dict[str, str]) -> object | None:
    """A group node, or None when this key is a leaf.

    Returns:
        The copied group.
    """
    if key in {"all", "any"} and isinstance(value, list):
        return [_child(item, names) for item in value]
    if key == "not":
        return _child(value, names)
    return None


def _child(value: object, names: dict[str, str]) -> object:
    """Copy a nested node.

    Returns:
        The copy, or the value when it is not an object.
    """
    copied = _object(value)
    if copied is None:
        return value
    return swap_accounts(copied, names)


def _object(value: object) -> dict[str, object] | None:
    """Copy a JSON object into a string-keyed dict.

    Returns:
        The copy, or None.
    """
    if not isinstance(value, dict):
        return None
    copied: dict[str, object] = {}
    for key, item in value.items():
        if isinstance(key, str):
            copied[key] = item
    return copied


def _unknown_child(key: str, child: object) -> str | None:
    """Look through a group for an account that is not an id.

    Returns:
        The value, or None.
    """
    if key in {"all", "any"} and isinstance(child, list):
        for item in child:
            found = _unknown_node(item)
            if found is not None:
                return found
        return None
    if key == "not":
        return _unknown_node(child)
    return None


def _unknown_node(value: object) -> str | None:
    """One nested node.

    Returns:
        The unknown account, or None.
    """
    copied = _object(value)
    if copied is None:
        return None
    return unknown_account(copied)


def _bad(value: object) -> str | None:
    """A string account value that is not a UUID.

    Returns:
        The value, or None.
    """
    if isinstance(value, str) and not _uuid(value):
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and not _uuid(item):
                return item
    return None


def _uuid(value: str) -> bool:
    """Return whether the text is an id."""
    try:
        UUID(value)
    except ValueError:
        return False
    return True
