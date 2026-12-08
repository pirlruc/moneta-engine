"""Scan registered lines against an unsaved draft. The scan does not write."""

from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.models import Txn
from moneta.rules.facts import txn_line
from moneta.rules.flags import differs, matched_draft, proposed, scope_changed, shadowed
from moneta.rules.scan_rows import current_parts, kinds_of, linked_ids, load_rows, pending_decided
from moneta.rules.sources import rule_names
from moneta_classify.rule_eval import CompiledRuleset, evaluate

_DRAFT = "draft"
_DAYS = {"3m": 92, "12m": 366, "24m": 731}


@dataclass
class _Bag:
    """Facts shared while one window is scored."""

    kinds: dict[UUID, str]
    current: dict[UUID, list[dict[str, object]]]
    linked: set[UUID]
    ruleset: CompiledRuleset
    names: dict[str, str]


def window_start(period: str, today: date) -> date | None:
    """The first value date of a test window.

    Returns:
        The date, or None for the whole ledger.
    """
    days = _DAYS.get(period)
    if days is None:
        return None
    return today - timedelta(days=days)


@dataclass(frozen=True)
class ScanQuery:
    """The window and page a test asked for."""

    period: str
    today: date
    account_ids: list[UUID] | None
    limit: int
    cursor: UUID | None


def scan(db: DbSession, ruleset: CompiledRuleset, query: ScanQuery) -> dict[str, object]:
    """Count matches and page a sample. Manual and linked lines are not changes.

    Returns:
        The counts and the page. The scan stops at 50 000 lines.
    """
    rows, truncated = load_rows(db, window_start(query.period, query.today), query.account_ids)
    sample, changes = _sample(db, rows, ruleset)
    page, nxt = _page(sample, query.limit, query.cursor)
    return {
        "matched_count": len(sample),
        "changes_count": changes,
        "pending_matched_count": pending_decided(db, ruleset),
        "truncated": truncated,
        "sample": page,
        "next_cursor": nxt,
    }


def _sample(
    db: DbSession,
    rows: list[Txn],
    ruleset: CompiledRuleset,
) -> tuple[list[dict[str, object]], int]:
    """Keep the lines the draft matches.

    Returns:
        The sample items and how many would change.
    """
    if not rows:
        return [], 0
    bag = _Bag(
        kinds_of(db, rows),
        current_parts(db, [row.id for row in rows]),
        linked_ids(db, [row.id for row in rows]),
        ruleset,
        rule_names(db),
    )
    items: list[dict[str, object]] = []
    changes = 0
    for row in rows:
        item, changed = _item(row, bag)
        if item is None:
            continue
        items.append(item)
        if changed:
            changes += 1
    return items, changes


def _item(row: Txn, bag: _Bag) -> tuple[dict[str, object] | None, bool]:
    """One sample row, when the draft matches.

    Returns:
        The view and whether it counts as a change, or nothing.
    """
    kind = bag.kinds.get(row.account_id, "checking")
    line = txn_line(row, kind)
    result = evaluate(bag.ruleset, line, explain=True)
    if not matched_draft(result, _DRAFT):
        return None, False
    held = bag.current.get(row.id, [])
    draft = proposed(result.action, row.amount_minor)
    manual = any(part.get("source") == "manual" for part in held)
    tied = row.id in bag.linked
    earlier, would = shadowed(result, _DRAFT, bag.names)
    changed = result.decided_by == _DRAFT and not manual and not tied and differs(held, draft)
    view: dict[str, object] = {
        "id": str(row.id),
        "description_norm": row.description_norm,
        "amount_minor": row.amount_minor,
        "current": held,
        "proposed": draft,
        "manual": manual,
        "scope_change": scope_changed(held, draft),
        "linked": tied,
        "shadowed_by": earlier,
        "would_shadow": would,
    }
    return view, changed


def _page(
    items: list[dict[str, object]],
    limit: int,
    cursor: UUID | None,
) -> tuple[list[dict[str, object]], str | None]:
    """Slice the sample after the cursor.

    Returns:
        The page and the next cursor.
    """
    start = _after(items, cursor)
    chosen = items[start : start + limit]
    if start + limit >= len(items) or not chosen:
        return chosen, None
    return chosen, str(chosen[-1]["id"])


def _after(items: list[dict[str, object]], cursor: UUID | None) -> int:
    """The index just after the cursor.

    Returns:
        Zero when there is no cursor.
    """
    if cursor is None:
        return 0
    token = str(cursor)
    for index, item in enumerate(items):
        if item.get("id") == token:
            return index + 1
    return 0
