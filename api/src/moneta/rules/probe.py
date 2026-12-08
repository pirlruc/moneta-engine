"""Try a rule before saving it. A trial does not register a line."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.outcome import Outcome
from moneta.models import Account, Allocation, Category, ImportRow, Scope, Subcategory, Txn
from moneta.rules.check import checked_action, checked_match, errors_of
from moneta.rules.facts import sign_of
from moneta.rules.probe_bodies import AdHoc, TestBody
from moneta.rules.scan import ScanQuery, scan
from moneta.rules.sources import compile_active
from moneta_classify.rule_eval import CompiledRuleset, SourceRule, evaluate
from moneta_classify.rule_line import LineAccount, LineText, RuleLine
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.fold import fold_label

_DRAFT = "draft"
_LAST = 1_000_000


def validate_draft(db: DbSession, match: dict[str, object], action: dict[str, object]) -> Outcome:
    """Check a draft and write nothing.

    Returns:
        `valid` or the contract errors.
    """
    tree, code, errors = checked_match(match)
    if tree is None or code is not None:
        return Outcome(422, code or "rule_invalid", {"errors": errors})
    parsed, action_code = checked_action(db, action)
    if parsed is None:
        return Outcome(422, action_code or "rule_invalid", {})
    return Outcome(200, None, {"valid": True})


def test_draft(db: DbSession, body: TestBody, today: date) -> Outcome:
    """Score a draft against a window or one synthetic line.

    Returns:
        The counts or the trace. Nothing is saved.
    """
    ruleset = _ruleset(db, body)
    if isinstance(ruleset, Outcome):
        return ruleset
    if body.ad_hoc is not None:
        return Outcome(200, None, {"ad_hoc": _adhoc(db, ruleset, body.ad_hoc, today)})
    if body.period is None:
        return Outcome(422, "invalid_body", {})
    query = ScanQuery(body.period, today, body.account_ids, body.limit, body.cursor)
    return Outcome(200, None, scan(db, ruleset, query))


def prefill(db: DbSession, item_id: UUID) -> Outcome:
    """Build an unsaved rule from a registered line or a staged row.

    Returns:
        The match and a classify action. Several parts keep the first part.
    """
    txn = db.get(Txn, item_id)
    if txn is not None:
        return Outcome(200, None, _from_txn(db, txn))
    row = db.get(ImportRow, item_id)
    if row is None:
        return Outcome(404, "not_found", {})
    return Outcome(200, None, _from_row(row))


def _ruleset(db: DbSession, body: TestBody) -> CompiledRuleset | Outcome:
    """Insert the draft at the requested priority.

    Returns:
        The ruleset, or a refusal.
    """
    tree, code, errors = checked_match(body.match)
    if tree is None or code is not None:
        return Outcome(422, code or "rule_invalid", {"errors": errors})
    action, action_code = checked_action(db, body.action)
    if action is None:
        return Outcome(422, action_code or "rule_invalid", {})
    priority = _LAST if body.priority is None else body.priority
    draft = SourceRule(_DRAFT, priority, action, tree, 0, True)
    try:
        return compile_active(db, draft)
    except ContractInvalid as exc:
        return Outcome(422, _regex_code(exc), {"errors": errors_of(exc)})


def _regex_code(exc: ContractInvalid) -> str:
    """The refusal code for a tree the compiler rejected.

    Returns:
        `invalid_regex` when RE2 rejected a pattern.
    """
    if any(error.code == "invalid_regex" for error in exc.errors):
        return "invalid_regex"
    return "rule_invalid"


def _adhoc(db: DbSession, ruleset: CompiledRuleset, body: AdHoc, today: date) -> dict[str, object]:
    """Explain one synthetic line.

    Returns:
        Whether it matched and the leaf trace.
    """
    folded = fold_label(body.description)
    amount = abs(body.amount_minor)
    if body.sign == "debit":
        amount = -amount
    line = RuleLine(
        LineText(folded, folded),
        LineAccount(str(body.account_id), _kind(db, body.account_id), "purchase"),
        body.sign,
        amount,
        None,
        today,
    )
    return _trace(ruleset, line)


def _trace(ruleset: CompiledRuleset, line: RuleLine) -> dict[str, object]:
    """The leaf-by-leaf trace for one line.

    Returns:
        The match flag and the trace.
    """
    result = evaluate(ruleset, line, explain=True)
    trace = result.trace or ()
    leaves: list[dict[str, object]] = []
    matched = False
    for item in trace:
        if item.rule_id == _DRAFT and item.matched:
            matched = True
        leaf: dict[str, object] = {
            "rule_id": item.rule_id,
            "matched": item.matched,
            "failed": list(item.failed),
        }
        leaves.append(leaf)
    return {"matched": matched, "decided": result.decided_by == _DRAFT, "trace": leaves}


def _kind(db: DbSession, account_id: UUID) -> str:
    """The account kind, or checking when the account is unknown.

    Returns:
        The kind.
    """
    account = db.get(Account, account_id)
    if account is None:
        return "checking"
    return account.kind


def _from_txn(db: DbSession, txn: Txn) -> dict[str, object]:
    """A draft from a confirmed line.

    Returns:
        The unsaved match and action.
    """
    parts = list(db.scalars(select(Allocation).where(Allocation.txn_id == txn.id)))
    return _document(txn.merchant_key, sign_of(txn.amount_minor), _first(db, parts), len(parts) > 1)


def _from_row(row: ImportRow) -> dict[str, object]:
    """A draft from a staged row.

    Returns:
        The unsaved match and action.
    """
    merchant = _text(row.parsed, "merchant_key")
    amount = row.parsed.get("amount_minor")
    sign = sign_of(amount) if isinstance(amount, int) else "debit"
    return _document(merchant or "", sign, _proposal_part(row), False)


def _document(
    merchant: str,
    sign: str,
    action: dict[str, object],
    several: bool,
) -> dict[str, object]:
    """The prefill JSON. It is not saved.

    Returns:
        The match, the action, and whether the line had several parts.
    """
    match: dict[str, object] = {
        "all": [
            {"field": "merchant", "op": "equals", "value": merchant},
            {"field": "sign", "op": "is", "value": sign},
        ]
    }
    return {"match": match, "action": action, "saved": False, "several_parts": several}


def _first(db: DbSession, parts: list[Allocation]) -> dict[str, object]:
    """A classify action from the first part.

    Returns:
        The action. An empty line still names the seeded category.
    """
    if not parts:
        return {"type": "classify", "scope_code": "joint", "category_code": "varias", "tags": []}
    return _classify(db, parts[0].scope_id, parts[0].category_id, parts[0].subcategory_id)


def _proposal_part(row: ImportRow) -> dict[str, object]:
    """A classify action from the first proposed part.

    Returns:
        The action.
    """
    raw = row.proposal.get("allocations") if row.proposal else None
    if not isinstance(raw, list) or not raw or not isinstance(raw[0], dict):
        return {"type": "classify", "scope_code": "joint", "category_code": "varias", "tags": []}
    part = raw[0]
    scope = part.get("scope_code")
    category = part.get("category_code")
    sub = part.get("subcategory_code")
    action: dict[str, object] = {
        "type": "classify",
        "scope_code": scope if isinstance(scope, str) else "joint",
        "category_code": category if isinstance(category, str) else "varias",
        "tags": [],
    }
    if isinstance(sub, str):
        action["subcategory_code"] = sub
    return action


def _classify(
    db: DbSession,
    scope_id: UUID,
    category_id: UUID,
    subcategory_id: UUID | None,
) -> dict[str, object]:
    """Codes for one confirmed part.

    Returns:
        A classify action.
    """
    scope = db.get(Scope, scope_id)
    category = db.get(Category, category_id)
    action: dict[str, object] = {
        "type": "classify",
        "scope_code": "" if scope is None else scope.code,
        "category_code": "" if category is None else category.code,
        "tags": [],
    }
    if subcategory_id is not None:
        sub = db.get(Subcategory, subcategory_id)
        if sub is not None:
            action["subcategory_code"] = sub.code
    return action


def _text(payload: dict[str, object], key: str) -> str | None:
    """Read one string.

    Returns:
        The text, or None.
    """
    value = payload.get(key)
    if isinstance(value, str):
        return value
    return None
