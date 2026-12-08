"""Build a reclassify preview. Registered lines stay as they are."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.sql import Select

from moneta.ledger.outcome import Outcome
from moneta.models import Allocation, ReclassifyItem, ReclassifyRun, Rule, Txn, TxnLink
from moneta.rules.actor import Actor
from moneta.rules.document import ruleset_version
from moneta.runs.bodies import RunBody, Window
from moneta.runs.parts import fingerprint, same, scope_change, snapshot
from moneta.runs.score import proposed, rules_for
from moneta_classify.rule_eval import CompiledRuleset

_STATUSES = {"not_found": 404}


@dataclass(frozen=True)
class _Mark:
    """How one line sits against the preview."""

    kind: str
    before: list[dict[str, object]]
    after: list[dict[str, object]]
    moved: bool


def open_run(db: DbSession, actor: Actor, body: RunBody) -> Outcome:
    """Store the lines a rule change would relabel. Nothing is allocated.

    Returns:
        The preview, or a refusal.
    """
    compiled = rules_for(db, body.kind, body.rule_id)
    if isinstance(compiled, str):
        return Outcome(_STATUSES.get(compiled, 422), compiled, {})
    counts, rows = _scan(db, body, compiled)
    digest = fingerprint([(str(txn.id), before) for txn, before, _after, _moved in rows])
    run = ReclassifyRun(
        kind=body.kind,
        rule_id=body.rule_id if body.kind == "rule" else None,
        rule_version=_version(db, body),
        ruleset_version=ruleset_version(db),
        filter=_filter(body.filter),
        status="previewed",
        counts=_stored(counts),
        result_hash=digest,
        created_by=actor.user_id,
    )
    db.add(run)
    db.flush()
    _items(db, run.id, rows)
    return Outcome(201, None, view_of(run))


def view_of(run: ReclassifyRun) -> dict[str, object]:
    """Copy a run for a response.

    Returns:
        The preview document.
    """
    body: dict[str, object] = {}
    body["id"] = str(run.id)
    body["kind"] = run.kind
    body["status"] = run.status
    body["result_hash"] = run.result_hash.hex()
    body["counts"] = run.counts
    body["ruleset_version"] = run.ruleset_version
    body["rule_id"] = None if run.rule_id is None else str(run.rule_id)
    return body


_Change = tuple[Txn, list[dict[str, object]], list[dict[str, object]], bool]


def _scan(
    db: DbSession,
    body: RunBody,
    rules: CompiledRuleset,
) -> tuple[dict[str, int], list[_Change]]:
    """Score every line in the window.

    Returns:
        The counts and the lines that would change.
    """
    derived = set(db.scalars(select(TxnLink.to_txn_id)))
    counts = _zero()
    rows: list[_Change] = []
    for txn in db.scalars(_window(body.filter)):
        mark = _judge(db, txn, rules, body.filter.include_manual, derived)
        _tally(counts, mark)
        if mark.kind == "change":
            rows.append((txn, mark.before, mark.after, mark.moved))
    return counts, rows


def _judge(
    db: DbSession,
    txn: Txn,
    rules: CompiledRuleset,
    include_manual: bool,
    derived: set[UUID],
) -> _Mark:
    """Classify one line as linked, manual, unchanged, or a change.

    Returns:
        The mark. The line is not written.
    """
    before = snapshot(db, txn.id)
    if txn.id in derived:
        return _Mark("linked", before, before, False)
    if _manual(db, txn.id) and not include_manual:
        return _Mark("manual", before, before, False)
    after = proposed(db, txn, rules)
    if after is None or same(before, after):
        return _Mark("same", before, before, False)
    return _Mark("change", before, after, scope_change(before, after))


def _manual(db: DbSession, txn_id: UUID) -> bool:
    """Return whether any part of the line was edited by hand."""
    stmt = select(Allocation.source).where(Allocation.txn_id == txn_id)
    return any(source == "manual" for source in db.scalars(stmt))


def _window(chosen: Window) -> Select[Txn]:
    """Select the registered lines inside the filter.

    Returns:
        The statement.
    """
    stmt = select(Txn).where(Txn.value_date >= chosen.start, Txn.value_date <= chosen.end)
    if chosen.account_ids:
        stmt = stmt.where(Txn.account_id.in_(chosen.account_ids))
    return stmt.order_by(Txn.value_date, Txn.id)


def _items(
    db: DbSession,
    run_id: UUID,
    rows: list[_Change],
) -> None:
    """Store one item per line that would change."""
    for txn, before, after, moved in rows:
        before_doc: dict[str, object] = {"parts": before}
        after_doc: dict[str, object] = {"parts": after, "scope_change": moved}
        db.add(
            ReclassifyItem(
                run_id=run_id,
                txn_id=txn.id,
                before=before_doc,
                after=after_doc,
                applied=False,
            )
        )


def _tally(counts: dict[str, int], mark: _Mark) -> None:
    """Add one line to the counts."""
    if mark.kind == "linked":
        counts["skipped_linked"] += 1
        return
    if mark.kind == "manual":
        counts["skipped_manual"] += 1
        return
    if mark.kind == "change":
        counts["would_change"] += 1
        if mark.moved:
            counts["scope_changes"] += 1
        return
    counts["unchanged"] += 1


def _version(db: DbSession, body: RunBody) -> int | None:
    """Return the rule version a single-rule preview used.

    Returns:
        The version, or None for a ruleset preview.
    """
    if body.kind != "rule" or body.rule_id is None:
        return None
    row = db.get(Rule, body.rule_id)
    if row is None:
        return None
    return row.version


def _filter(chosen: Window) -> dict[str, object]:
    """Store the filter that produced the preview.

    Returns:
        The JSON object.
    """
    stored: dict[str, object] = {}
    stored["from"] = chosen.start.isoformat()
    stored["to"] = chosen.end.isoformat()
    stored["include_manual"] = chosen.include_manual
    if chosen.account_ids:
        stored["account_ids"] = [str(item) for item in chosen.account_ids]
    return stored


def _zero() -> dict[str, int]:
    """Return the five counts a preview reports.

    Returns:
        Zeroed counts.
    """
    return {
        "would_change": 0,
        "scope_changes": 0,
        "unchanged": 0,
        "skipped_manual": 0,
        "skipped_linked": 0,
    }


def _stored(counts: dict[str, int]) -> dict[str, object]:
    """Copy counts into the JSON column.

    Returns:
        The stored object.
    """
    stored: dict[str, object] = {}
    for key, value in counts.items():
        stored[key] = value
    return stored
