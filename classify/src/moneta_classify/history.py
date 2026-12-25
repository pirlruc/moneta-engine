"""Merchant history. A match is a proposal, not a registered line."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from decimal import Decimal
from fractions import Fraction

from moneta_classify.history_split import stable_parts
from moneta_classify.history_types import HistoryHit, HistoryQuery, PastLine, PastPart
from moneta_classify.splitter import allocate
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource
from moneta_contracts.templates import RatioPart

_MIN_COUNT = 3
_MIN_SHARE = Fraction(4, 5)
_MILLI = Decimal("0.001")


def index_past(past: Sequence[PastLine]) -> dict[tuple[str, str], tuple[PastLine, ...]]:
    """Group confirmed lines so that a batch reads each merchant once.

    Returns:
        The lines keyed by merchant and sign, in their first order.
    """
    groups: defaultdict[tuple[str, str], list[PastLine]] = defaultdict(list)
    for line in past:
        groups[line.merchant_key, line.sign].append(line)
    return {key: tuple(lines) for key, lines in groups.items()}


def match_history(query: HistoryQuery, past: Sequence[PastLine]) -> HistoryHit | None:
    """Propose a repeated label, or a stable split, for one merchant and sign.

    The window is the lines whose value date is on or after `query.since`.
    The line named by `query.exclude` does not vote, so no line proposes itself.
    Three lines are required. The winning label or split needs an 80% share.
    Confidence is that share times `min(1, n / 10)`.

    Returns:
        A proposal, or nothing when the history is too thin or too mixed.
    """
    chosen = _same(query, past)
    if len(chosen) < _MIN_COUNT:
        return None
    found = stable_parts(chosen)
    if found is not None:
        parts, count = found
        return _hit(query.amount_minor, parts, _share(count, len(chosen)), len(chosen))
    return _from_label(query, chosen)


def _same(query: HistoryQuery, past: Sequence[PastLine]) -> tuple[PastLine, ...]:
    """Keep lines of the same merchant and sign inside the window.

    Returns:
        The lines that can vote.
    """
    return tuple(
        line
        for line in past
        if line.merchant_key == query.merchant_key
        and line.sign == query.sign
        and line.value_date >= query.since
        and line.parts
        and not _excluded(query, line)
    )


def _excluded(query: HistoryQuery, line: PastLine) -> bool:
    """Return whether a past line is the one being scored.

    Returns:
        True when both carry the same id.
    """
    return query.exclude is not None and line.line_id == query.exclude


def _from_label(query: HistoryQuery, lines: Sequence[PastLine]) -> HistoryHit | None:
    """Propose the single-part label when it covers at least 80% of the lines.

    Returns:
        A one-part proposal, or nothing.
    """
    found = _top_label(lines)
    if found is None:
        return None
    count, part = found
    share = _share(count, len(lines))
    if share < _MIN_SHARE:
        return None
    return _hit(query.amount_minor, (part,), share, len(lines))


def _top_label(lines: Sequence[PastLine]) -> tuple[int, PastPart] | None:
    """Count single-part lines by label.

    Returns:
        The winning count and one part that carries that label.
    """
    singles = [line.parts[0] for line in lines if len(line.parts) == 1]
    if not singles:
        return None
    counts = Counter(_key(part) for part in singles)
    key, count = counts.most_common(1)[0]
    part = next(part for part in singles if _key(part) == key)
    return count, part


def _key(part: PastPart) -> tuple[str, str, str]:
    """Return the label of a single-part line.

    Returns:
        Scope, category, and subcategory.
    """
    return (part.scope_code, part.category_code, part.subcategory_code or "")


def _share(count: int, total: int) -> Fraction:
    """Return `count / total`.

    Returns:
        The share of `count` in `total`.
    """
    return Fraction(count, total)


def _hit(total: int, parts: tuple[PastPart, ...], share: Fraction, count: int) -> HistoryHit:
    """Scale the reference parts onto the line being proposed.

    Returns:
        Draft allocations and the history confidence.
    """
    amounts = _amounts(total, parts)
    drafts = tuple(_draft(part, amount) for part, amount in zip(parts, amounts, strict=True))
    return HistoryHit(drafts, _confidence(share, count), count, _shown(share))


def _amounts(total: int, parts: tuple[PastPart, ...]) -> list[int]:
    """Give a single label the whole line, or share a split by its weights.

    Returns:
        One signed amount per part. The amounts add up to `total`.
    """
    if len(parts) == 1:
        return [total]
    weights = tuple(_ratio(part) for part in parts)
    return allocate(total, weights)


def _ratio(part: PastPart) -> RatioPart:
    """Use a part's magnitude as its split weight.

    Returns:
        A ratio part with the same labels.
    """
    return RatioPart(
        scope_code=part.scope_code,
        category_code=part.category_code,
        subcategory_code=part.subcategory_code,
        part="ratio",
        weight=max(abs(part.amount_minor), 1),
    )


def _draft(part: PastPart, amount: int) -> AllocationDraft:
    """Build one history allocation.

    Returns:
        A draft whose source is history.
    """
    return AllocationDraft(
        scope_code=part.scope_code,
        category_code=part.category_code,
        subcategory_code=part.subcategory_code,
        amount_minor=amount,
        source=AllocationSource.HISTORY,
    )


def _confidence(share: Fraction, count: int) -> Decimal:
    """Return `share * min(1, n / 10)`, to the thousandth.

    Returns:
        The confidence in the range 0 to 1.
    """
    factor = min(Fraction(1), Fraction(count, 10))
    value = share * factor
    return _shown(value)


def _shown(share: Fraction) -> Decimal:
    """Round an exact share to the thousandth.

    Returns:
        The decimal share.
    """
    exact = Decimal(share.numerator) / Decimal(share.denominator)
    return exact.quantize(_MILLI)
