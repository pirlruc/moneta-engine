"""Rule condition trees. The root is a group, and limits fail with a JSON Pointer."""

from collections.abc import Mapping
from typing import cast

from pydantic import BaseModel, ConfigDict

from moneta_contracts.enums import MatchField
from moneta_contracts.errors import ContractInvalid, join_pointer
from moneta_contracts.rule_actions import ClassifyAction, SplitAction, TagAction
from moneta_contracts.rule_limits import _GROUP_KEYS, _MAX_DEPTH, _MAX_LEAVES, _OPS, Code, _Walk
from moneta_contracts.rule_numbers import (
    _check_amount,
    _check_between,
    _check_currencies,
    _check_dates,
)
from moneta_contracts.rule_text import (
    _check_enum_list,
    _check_string_list,
    _check_text,
    _check_uuids,
)

__all__ = [
    "ClassifyAction",
    "Code",
    "RuleMatch",
    "SplitAction",
    "TagAction",
    "parse_match",
]


def _as_mapping(node: object, pointer: str, walk: _Walk) -> Mapping[str, object] | None:
    """Return the node when it is an object, and record an error otherwise."""
    if isinstance(node, Mapping):
        return cast("Mapping[str, object]", node)
    walk.add(pointer, "not_an_object", "a condition must be an object")
    return None


def _shape(node: Mapping[str, object], pointer: str, walk: _Walk) -> str | None:
    """Return all, any, not, or leaf. None means the node was rejected."""
    unknown = set(node) - {"all", "any", "not", "field", "op", "value"}
    if unknown:
        walk.add(pointer, "unknown_key", "unexpected field")
        return None
    present = [key for key in _GROUP_KEYS if key in node]
    leaf = "field" in node or "op" in node
    if len(present) + int(leaf) != 1:
        walk.add(pointer, "mixed_node", "use exactly one of all, any, not, or a field")
        return None
    if present:
        return present[0]
    return "leaf"


def _rejects_presence(op: str, node: Mapping[str, object], pointer: str, walk: _Walk) -> bool:
    """Handle operators that take no value.

    Returns:
        Whether this operator was a presence check.
    """
    if op not in {"is_set", "is_not_set"}:
        return False
    if "value" in node and node["value"] is not None:
        walk.add(pointer, "invalid_value", "this operator takes no value")
    return True


def _check_text_field(op: str, value: object, pointer: str, walk: _Walk) -> None:
    """Check a description or merchant value."""
    if op == "in":
        _check_string_list(value, pointer, walk)
        return
    _check_text(value, pointer, walk)


def _check_typed_field(
    field: MatchField, op: str, value: object, pointer: str, walk: _Walk
) -> None:
    """Check a non-text leaf value."""
    if field is MatchField.ACCOUNT:
        _check_uuids(value, pointer, walk)
    elif field is MatchField.AMOUNT:
        _check_amount(op, value, pointer, walk)
    elif field is MatchField.ORIGINAL_CURRENCY:
        _check_currencies(value, pointer, walk)
    elif field is MatchField.DAY_OF_MONTH:
        _check_between(value, pointer, walk, day=True)
    elif field is MatchField.VALUE_DATE:
        _check_dates(value, op, pointer, walk)
    elif field is MatchField.SIGN:
        _check_enum_list(field, [value], pointer, walk)
    else:
        _check_enum_list(field, value, pointer, walk)


def _check_leaf_value(
    field: MatchField, op: str, node: Mapping[str, object], pointer: str, walk: _Walk
) -> None:
    """Check the value of a leaf against the field and operator."""
    value_pointer = join_pointer(pointer, "value")
    if _rejects_presence(op, node, value_pointer, walk):
        return
    if "value" not in node:
        walk.add(value_pointer, "invalid_value", "missing value")
        return
    value = node["value"]
    if field in {MatchField.DESCRIPTION, MatchField.MERCHANT}:
        _check_text_field(op, value, value_pointer, walk)
        return
    _check_typed_field(field, op, value, value_pointer, walk)


def _check_leaf(node: Mapping[str, object], pointer: str, walk: _Walk) -> None:
    """Check one condition, counting it toward the leaf limit."""
    walk.leaves += 1
    if walk.leaves > _MAX_LEAVES:
        if not walk.leaf_overflow:
            walk.add(pointer, "too_many_leaves", "a rule has at most 20 conditions")
            walk.leaf_overflow = True
        return
    raw_field = node.get("field")
    raw_op = node.get("op")
    if not isinstance(raw_field, str):
        walk.add(join_pointer(pointer, "field"), "unknown_field", "unknown field")
        return
    try:
        field = MatchField(raw_field)
    except ValueError:
        walk.add(join_pointer(pointer, "field"), "unknown_field", "unknown field")
        return
    if not isinstance(raw_op, str) or raw_op not in _OPS[field]:
        walk.add(
            join_pointer(pointer, "op"), "unknown_operator", "operator is not valid for this field"
        )
        return
    _check_leaf_value(field, raw_op, node, pointer, walk)


def _walk(node: object, pointer: str, depth: int, walk: _Walk, *, root: bool) -> None:
    """Walk one node, enforcing depth and the root-group rule."""
    if depth > _MAX_DEPTH:
        walk.add(pointer, "too_deep", "conditions nest at most 4 levels")
        return
    mapping = _as_mapping(node, pointer, walk)
    if mapping is None:
        return
    shape = _shape(mapping, pointer, walk)
    if shape is None:
        return
    if shape == "leaf":
        if root:
            walk.add(pointer, "root_must_be_group", "the root match is all, any, or not")
            return
        _check_leaf(mapping, pointer, walk)
        return
    _walk_group(mapping, shape, pointer, depth, walk)


def _walk_group(
    mapping: Mapping[str, object], key: str, pointer: str, depth: int, walk: _Walk
) -> None:
    """Walk the children of all, any, or not."""
    child = mapping[key]
    child_pointer = join_pointer(pointer, key)
    if key == "not":
        _walk(child, child_pointer, depth + 1, walk, root=False)
        return
    if not isinstance(child, list) or not child:
        walk.add(child_pointer, "empty_group", "a group needs at least one condition")
        return
    for index, item in enumerate(child):
        _walk(item, join_pointer(child_pointer, str(index)), depth + 1, walk, root=False)


class RuleMatch(BaseModel):
    """A validated condition tree. Build it with `parse_match`."""

    model_config = ConfigDict(extra="forbid")

    tree: dict[str, object]


def parse_match(payload: object) -> RuleMatch:
    """Validate a condition tree.

    Returns:
        The accepted tree.

    Raises:
        ContractInvalid: A node breaks a structural or value rule. Pointers name the node.
    """
    walk = _Walk()
    _walk(payload, "/match", 1, walk, root=True)
    if walk.errors:
        raise ContractInvalid(walk.errors)
    return RuleMatch(tree=cast(dict[str, object], payload))
