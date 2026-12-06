"""Text, enum, and account-id checks for one rule leaf."""

from uuid import UUID

from moneta_contracts.enums import MatchField
from moneta_contracts.errors import join_pointer
from moneta_contracts.rule_limits import _ENUM_VALUES, _MAX_IN, _MAX_TEXT, _Walk


def _check_text(value: object, pointer: str, walk: _Walk) -> None:
    """Require one non-blank string of at most 200 characters."""
    if not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT:
        walk.add(pointer, "invalid_value", "text must be 1 to 200 characters")


def _check_string_list(value: object, pointer: str, walk: _Walk) -> None:
    """Require one to fifty text values."""
    if not isinstance(value, list) or not value or len(value) > _MAX_IN:
        walk.add(pointer, "invalid_value", "in accepts 1 to 50 values")
        return
    for index, item in enumerate(value):
        _check_text(item, join_pointer(pointer, str(index)), walk)


def _check_enum_list(field: MatchField, value: object, pointer: str, walk: _Walk) -> None:
    """Require one to fifty values from the field's enum."""
    allowed = _ENUM_VALUES[field]
    if not isinstance(value, list) or not value or len(value) > _MAX_IN:
        walk.add(pointer, "invalid_value", "in accepts 1 to 50 values")
        return
    for index, item in enumerate(value):
        if item not in allowed:
            walk.add(join_pointer(pointer, str(index)), "invalid_value", "unknown value")


def _check_uuids(value: object, pointer: str, walk: _Walk) -> None:
    """Require one to fifty account ids."""
    if not isinstance(value, list) or not value or len(value) > _MAX_IN:
        walk.add(pointer, "invalid_value", "in accepts 1 to 50 account ids")
        return
    for index, item in enumerate(value):
        if not isinstance(item, str):
            walk.add(join_pointer(pointer, str(index)), "invalid_value", "expected a uuid")
            continue
        try:
            UUID(item)
        except ValueError:
            walk.add(join_pointer(pointer, str(index)), "invalid_value", "expected a uuid")
