"""Walk a condition tree with the standard library. Tests compare it to the compiler."""

import re
from collections.abc import Mapping
from datetime import date

from moneta_classify.rule_line import RuleLine
from moneta_classify.rule_nodes import (
    amount_op,
    combine_all,
    combine_any,
    combine_not,
    date_op,
    haystack,
    member,
    text_op,
)
from moneta_classify.rule_values import (
    as_date,
    as_pair,
    as_strings,
    as_text,
    as_whole,
    first_of,
    second_of,
)
from moneta_contracts.errors import join_pointer
from moneta_contracts.fold import fold_label


def interpret(
    node: Mapping[str, object],
    line: RuleLine,
    pointer: str = "/match",
) -> tuple[str, ...]:
    """Return the leaf pointers that failed. Empty means the node matched.

    Returns:
        The failed pointers, in walk order.
    """
    if "all" in node:
        return combine_all(_walk(node["all"], line, join_pointer(pointer, "all")))
    if "any" in node:
        return combine_any(_walk(node["any"], line, join_pointer(pointer, "any")))
    if "not" in node:
        child_pointer = join_pointer(pointer, "not")
        return combine_not(_one(node["not"], line, child_pointer), child_pointer)
    return _leaf(node, line, pointer)


def _walk(value: object, line: RuleLine, pointer: str) -> list[tuple[str, ...]]:
    """Interpret each child.

    Returns:
        One failure tuple per child.
    """
    if not isinstance(value, list):
        return []
    found: list[tuple[str, ...]] = []
    for index, item in enumerate(value):
        if isinstance(item, Mapping):
            found.append(interpret(item, line, join_pointer(pointer, str(index))))
    return found


def _one(value: object, line: RuleLine, pointer: str) -> tuple[str, ...]:
    """Interpret a not-child.

    Returns:
        The child's failures, or the pointer when the child is missing.
    """
    if isinstance(value, Mapping):
        return interpret(value, line, pointer)
    return (pointer,)


def _leaf(node: Mapping[str, object], line: RuleLine, pointer: str) -> tuple[str, ...]:
    """Return the pointer when the leaf does not hold.

    Returns:
        One pointer, or none.
    """
    if _holds(node, line):
        return ()
    return (pointer,)


def _holds(node: Mapping[str, object], line: RuleLine) -> bool:
    """Return whether the raw leaf matches.

    Returns:
        True when the leaf holds.
    """
    field = as_text(node.get("field"))
    if field in {"description", "merchant", "amount"}:
        return _text_or_amount(field, node, line)
    return _rest(field, node, line)


def _text_or_amount(field: str, node: Mapping[str, object], line: RuleLine) -> bool:
    """Match a text or amount leaf.

    Returns:
        True when it holds.
    """
    op = as_text(node.get("op"))
    value = node.get("value")
    if field == "amount":
        return _amount(op, value, abs(line.amount_minor))
    return _text_leaf(field, op, value, line)


def _rest(field: str, node: Mapping[str, object], line: RuleLine) -> bool:
    """Match a date, identity, or sign leaf.

    Returns:
        True when it holds.
    """
    op = as_text(node.get("op"))
    value = node.get("value")
    if field == "day_of_month":
        low, high = as_pair(value)
        return low <= line.value_date.day <= high
    if field == "value_date":
        return _dates(op, value, line.value_date)
    if field == "sign":
        return line.sign == as_text(value)
    if op == "is_set":
        return line.original_currency is not None
    if op == "is_not_set":
        return line.original_currency is None
    return member(field, line) in as_strings(value)


def _text_leaf(field: str, op: str, value: object, line: RuleLine) -> bool:
    """Match a description or merchant leaf with `str` and `re`.

    Returns:
        True when it holds.
    """
    text = haystack(field, line)
    if op == "regex" and isinstance(value, str):
        return _search(value, text)
    if op == "in":
        return text in tuple(fold_label(item) for item in as_strings(value))
    if isinstance(value, str):
        return text_op(op, text, fold_label(value))
    return False


def _amount(op: str, value: object, magnitude: int) -> bool:
    """Match an absolute amount.

    Returns:
        True when it holds.
    """
    if op == "between":
        low, high = as_pair(value)
        return amount_op(op, magnitude, low, high)
    return amount_op(op, magnitude, as_whole(value), None)


def _dates(op: str, value: object, current: date) -> bool:
    """Match a value date.

    Returns:
        True when it holds.
    """
    if op == "between":
        start = as_date(as_text(first_of(value)))
        end = as_date(as_text(second_of(value)))
        return date_op(op, current, start, end)
    return date_op(op, current, as_date(as_text(value)), None)


def _search(pattern: str, text: str) -> bool:
    """Search with the standard library, unanchored.

    Returns:
        True when the pattern occurs. An invalid pattern does not match.
    """
    try:
        return re.search(pattern, text) is not None
    except re.error:
        return False
