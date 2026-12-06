"""Limits shared by every rule-tree check."""

from typing import Annotated

from pydantic import Field

from moneta_contracts.enums import AccountKind, MatchField, Sign, TxnType
from moneta_contracts.errors import FieldError

_MAX_DEPTH = 4
_MAX_LEAVES = 20
_MAX_IN = 50
_MAX_TEXT = 200
_GROUP_KEYS = ("all", "any", "not")
_TEXT_OPS = frozenset({"equals", "contains", "starts_with", "ends_with", "in", "regex"})
_AMOUNT_OPS = frozenset({"eq", "lt", "lte", "gt", "gte", "between"})
_ORDERED_OPS = frozenset({"between", "gte", "lte"})
_OPS: dict[MatchField, frozenset[str]] = {
    MatchField.DESCRIPTION: _TEXT_OPS,
    MatchField.MERCHANT: _TEXT_OPS,
    MatchField.ACCOUNT: frozenset({"in"}),
    MatchField.ACCOUNT_KIND: frozenset({"in"}),
    MatchField.TXN_TYPE: frozenset({"in"}),
    MatchField.SIGN: frozenset({"is"}),
    MatchField.AMOUNT: _AMOUNT_OPS,
    MatchField.ORIGINAL_CURRENCY: frozenset({"in", "is_set", "is_not_set"}),
    MatchField.DAY_OF_MONTH: frozenset({"between"}),
    MatchField.VALUE_DATE: _ORDERED_OPS,
}
Code = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
_ENUM_VALUES: dict[MatchField, frozenset[str]] = {
    MatchField.ACCOUNT_KIND: frozenset(item.value for item in AccountKind),
    MatchField.TXN_TYPE: frozenset(item.value for item in TxnType),
    MatchField.SIGN: frozenset(item.value for item in Sign),
}


class _Walk:
    """Mutable counters for one validation."""

    def __init__(self) -> None:
        self.errors: list[FieldError] = []
        self.leaves = 0
        self.leaf_overflow = False

    def add(self, pointer: str, code: str, message: str) -> None:
        """Record one field error."""
        self.errors.append(FieldError(pointer=pointer, code=code, message=message))
