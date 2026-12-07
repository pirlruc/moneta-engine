"""Turn a validated tree into nodes. Regex is compiled here."""

from collections.abc import Mapping

from moneta_classify.rule_nodes import (
    AllNode,
    AmountNode,
    AnyNode,
    DateNode,
    DayNode,
    Node,
    NotNode,
    PresenceNode,
    RegexNode,
    SetNode,
    SignNode,
    TextInNode,
    TextNode,
)
from moneta_classify.rule_regex import compile_regex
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


def compile_tree(node: Mapping[str, object], pointer: str) -> Node:
    """Compile one validated node.

    Returns:
        The node. A regex that RE2 rejects raises ContractInvalid.
    """
    if "all" in node:
        return AllNode(_children(node["all"], join_pointer(pointer, "all")))
    if "any" in node:
        return AnyNode(_children(node["any"], join_pointer(pointer, "any")))
    if "not" in node:
        child_pointer = join_pointer(pointer, "not")
        return NotNode(_child(node["not"], child_pointer), child_pointer)
    return _leaf(node, pointer)


def _children(value: object, pointer: str) -> tuple[Node, ...]:
    """Compile a group.

    Returns:
        The child nodes.
    """
    if not isinstance(value, list):
        return ()
    found: list[Node] = []
    for index, item in enumerate(value):
        if isinstance(item, Mapping):
            found.append(compile_tree(item, join_pointer(pointer, str(index))))
    return tuple(found)


def _child(value: object, pointer: str) -> Node:
    """Compile the child of a not-node.

    Returns:
        The child, or a sign leaf when the tree was not validated.
    """
    if isinstance(value, Mapping):
        return compile_tree(value, pointer)
    return SignNode(pointer, "")


def _leaf(node: Mapping[str, object], pointer: str) -> Node:
    """Compile one leaf.

    Returns:
        The leaf.
    """
    field = as_text(node.get("field"))
    op = as_text(node.get("op"))
    value = node.get("value")
    if field in {"description", "merchant"}:
        return _text_leaf(field, op, value, pointer)
    if field == "amount":
        return _amount_leaf(op, value, pointer)
    if field in {"value_date", "day_of_month"}:
        return _when_leaf(field, op, value, pointer)
    return _id_leaf(field, op, value, pointer)


def _text_leaf(field: str, op: str, value: object, pointer: str) -> Node:
    """Compile a description or merchant leaf.

    Returns:
        The leaf.
    """
    if op == "regex":
        pattern = compile_regex(as_text(value), join_pointer(pointer, "value"))
        return RegexNode(pointer, field, pattern)
    if op == "in":
        folded = tuple(fold_label(item) for item in as_strings(value))
        return TextInNode(pointer, field, folded)
    return TextNode(pointer, field, op, fold_label(as_text(value)))


def _amount_leaf(op: str, value: object, pointer: str) -> AmountNode:
    """Compile an amount leaf.

    Returns:
        The leaf.
    """
    if op == "between":
        low, high = as_pair(value)
        return AmountNode(pointer, op, low, high)
    return AmountNode(pointer, op, as_whole(value), None)


def _when_leaf(field: str, op: str, value: object, pointer: str) -> Node:
    """Compile a date or day leaf.

    Returns:
        The leaf.
    """
    if field == "day_of_month":
        low, high = as_pair(value)
        return DayNode(pointer, low, high)
    start_value = first_of(value) if op == "between" else value
    end = as_date(as_text(second_of(value))) if op == "between" else None
    return DateNode(pointer, op, as_date(as_text(start_value)), end)


def _id_leaf(field: str, op: str, value: object, pointer: str) -> Node:
    """Compile an account, sign, or currency leaf.

    Returns:
        The leaf.
    """
    if field == "sign":
        return SignNode(pointer, as_text(value))
    if op == "is_set":
        return PresenceNode(pointer, True)
    if op == "is_not_set":
        return PresenceNode(pointer, False)
    return SetNode(pointer, field, as_strings(value))
