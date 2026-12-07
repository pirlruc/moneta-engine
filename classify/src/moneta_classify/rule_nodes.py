"""Compiled condition nodes and the comparisons they share."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from moneta_classify.rule_line import RuleLine
from moneta_classify.rule_regex import CompiledRegex
from moneta_contracts.fold import fold_label


@dataclass(frozen=True)
class Node:
    """A compiled condition."""


@dataclass(frozen=True)
class AllNode(Node):
    """Every child must match."""

    children: tuple[Node, ...]


@dataclass(frozen=True)
class AnyNode(Node):
    """One child must match."""

    children: tuple[Node, ...]


@dataclass(frozen=True)
class NotNode(Node):
    """The child must not match."""

    child: Node
    pointer: str


@dataclass(frozen=True)
class TextNode(Node):
    """A folded description or merchant comparison."""

    pointer: str
    field: str
    op: str
    folded: str


@dataclass(frozen=True)
class TextInNode(Node):
    """A folded description or merchant is one of these values."""

    pointer: str
    field: str
    folded: tuple[str, ...]


@dataclass(frozen=True)
class RegexNode(Node):
    """An unanchored pattern on a description or merchant."""

    pointer: str
    field: str
    pattern: CompiledRegex


@dataclass(frozen=True)
class AmountNode(Node):
    """A comparison against the absolute amount."""

    pointer: str
    op: str
    bound: int
    high: int | None


@dataclass(frozen=True)
class DateNode(Node):
    """A comparison against the value date."""

    pointer: str
    op: str
    start: date
    end: date | None


@dataclass(frozen=True)
class DayNode(Node):
    """An inclusive day-of-month range."""

    pointer: str
    low: int
    high: int


@dataclass(frozen=True)
class SetNode(Node):
    """Membership of an account, kind, type, or currency."""

    pointer: str
    field: str
    values: tuple[str, ...]


@dataclass(frozen=True)
class SignNode(Node):
    """The line's sign."""

    pointer: str
    value: str


@dataclass(frozen=True)
class PresenceNode(Node):
    """Whether an original currency is present."""

    pointer: str
    present: bool


_LEAVES = (
    TextNode,
    TextInNode,
    RegexNode,
    AmountNode,
    DateNode,
    DayNode,
    SetNode,
    SignNode,
    PresenceNode,
)


def combine_all(parts: list[tuple[str, ...]]) -> tuple[str, ...]:
    """Collect every failed leaf under an all-group.

    Returns:
        The failed pointers. Empty when every child matched.
    """
    failed: list[str] = []
    for part in parts:
        failed.extend(part)
    return tuple(failed)


def combine_any(parts: list[tuple[str, ...]]) -> tuple[str, ...]:
    """Succeed when one child matches.

    Returns:
        No pointers when a child matched, otherwise every failed leaf.
    """
    failed: list[str] = []
    for part in parts:
        if not part:
            return ()
        failed.extend(part)
    return tuple(failed)


def combine_not(inner: tuple[str, ...], pointer: str) -> tuple[str, ...]:
    """Invert a child.

    Returns:
        The not-pointer when the child matched, otherwise nothing.
    """
    if inner:
        return ()
    return (pointer,)


def match_node(node: Node, line: RuleLine) -> tuple[str, ...]:
    """Return the leaf pointers that failed. Empty means the node matched.

    Returns:
        The failed pointers.
    """
    if isinstance(node, AllNode):
        parts = [match_node(child, line) for child in node.children]
        return combine_all(parts)
    if isinstance(node, AnyNode):
        parts = [match_node(child, line) for child in node.children]
        return combine_any(parts)
    if isinstance(node, NotNode):
        return combine_not(match_node(node.child, line), node.pointer)
    return _leaf(node, line)


def text_op(op: str, text: str, expected: str) -> bool:
    """Compare folded text.

    Returns:
        Whether the operator holds.
    """
    if op == "equals":
        return text == expected
    if op == "contains":
        return expected in text
    if op == "starts_with":
        return text.startswith(expected)
    return text.endswith(expected)


def amount_op(op: str, magnitude: int, bound: int, high: int | None) -> bool:
    """Compare an absolute amount. Between is inclusive.

    Returns:
        Whether the operator holds.
    """
    if op == "between":
        return bound <= magnitude <= (bound if high is None else high)
    if op == "eq":
        return magnitude == bound
    if op == "lt":
        return magnitude < bound
    if op == "lte":
        return magnitude <= bound
    if op == "gt":
        return magnitude > bound
    return magnitude >= bound


def date_op(op: str, value: date, start: date, end: date | None) -> bool:
    """Compare a date. Between is inclusive.

    Returns:
        Whether the operator holds.
    """
    if op == "between":
        return start <= value <= (start if end is None else end)
    if op == "gte":
        return value >= start
    return value <= start


def haystack(field: str, line: RuleLine) -> str:
    """Return the folded description or merchant.

    Returns:
        The text the leaf compares.
    """
    if field == "merchant":
        return fold_label(line.text.merchant_key)
    return fold_label(line.text.description_norm)


def member(field: str, line: RuleLine) -> str:
    """Return the account fact a set leaf compares.

    Returns:
        The fact, or an empty string when the currency is absent.
    """
    if field == "account":
        return line.account.account_id
    if field == "account_kind":
        return line.account.account_kind
    if field == "txn_type":
        return line.account.txn_type
    if line.original_currency is None:
        return ""
    return line.original_currency


def _leaf(node: Node, line: RuleLine) -> tuple[str, ...]:
    """Return the leaf pointer when it does not match.

    Returns:
        One pointer, or none.
    """
    if isinstance(node, _LEAVES) and not _holds(node, line):
        return (node.pointer,)
    return ()


def _holds(node: Node, line: RuleLine) -> bool:
    """Return whether one leaf matches the line.

    Returns:
        True when the leaf holds.
    """
    if isinstance(node, TextNode | TextInNode | RegexNode):
        return _text_holds(node, line)
    if isinstance(node, AmountNode):
        return amount_op(node.op, abs(line.amount_minor), node.bound, node.high)
    if isinstance(node, DateNode):
        return date_op(node.op, line.value_date, node.start, node.end)
    if isinstance(node, DayNode):
        return node.low <= line.value_date.day <= node.high
    if isinstance(node, SetNode | SignNode | PresenceNode):
        return _id_holds(node, line)
    return False


def _text_holds(node: TextNode | TextInNode | RegexNode, line: RuleLine) -> bool:
    """Return whether a text leaf matches.

    Returns:
        True when the text comparison holds.
    """
    text = haystack(node.field, line)
    if isinstance(node, TextNode):
        return text_op(node.op, text, node.folded)
    if isinstance(node, TextInNode):
        return text in node.folded
    return node.pattern.found_in(text)


def _id_holds(node: SetNode | SignNode | PresenceNode, line: RuleLine) -> bool:
    """Return whether an identity leaf matches.

    Returns:
        True when the account, sign, or currency check holds.
    """
    if isinstance(node, SignNode):
        return line.sign == node.value
    if isinstance(node, PresenceNode):
        return (line.original_currency is not None) is node.present
    return member(node.field, line) in node.values
