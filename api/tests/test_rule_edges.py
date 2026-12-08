"""Branches of the rule probe that a single happy path does not reach."""

from datetime import date
from uuid import uuid4

from moneta.jobs.refresh import _line, _part, batch_of
from moneta.models import Account, ImportRow
from moneta.rules.facts import sign_of, staged_of
from moneta.rules.flags import differs, proposed, scope_changed, shadowed
from moneta.rules.probe import _from_row, _proposal_part
from moneta.rules.scan import _after, _page, window_start
from moneta.rules.scan_rows import current_parts, linked_ids, load_rows
from moneta_classify.rule_eval import RuleResult, RuleTrace
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource
from moneta_contracts.rule_actions import ClassifyAction, TagAction
from test_worker import _db

_TODAY = date(2026, 6, 1)


def test_a_credit_and_a_broken_date_are_readable() -> None:
    """Credit, a bad date, and a missing field are all readable."""
    assert sign_of(10) == "credit"
    assert staged_of({}) is None
    assert staged_of(_staged("nope")) is None
    assert staged_of(_staged("2024-99-99")) is None


def test_a_window_starts_on_the_clock() -> None:
    """`all` is the whole ledger and `3m` is a date."""
    found = staged_of(_staged("2024-01-02"))
    assert found is not None
    assert found.amount == -10
    assert window_start("all", _TODAY) is None
    assert window_start("3m", _TODAY) is not None


def test_shadow_names_the_earlier_rule() -> None:
    """An empty trace, a later match, and another winner."""
    empty = RuleResult(None, None, None, (), (), ())
    assert shadowed(empty, "draft", {}) == (None, False)
    later = _trace("draft", True)
    assert shadowed(later, "draft", {})[1] is True
    alone = RuleResult("draft", 1, None, (), (), (RuleTrace("draft", True, ()),))
    assert shadowed(alone, "draft", {}) == (None, False)
    other = RuleResult("other", 1, None, (), (), (RuleTrace("draft", True, ()),))
    named, would = shadowed(other, "draft", {})
    assert named == {"id": "other", "name": ""}
    assert would is False


def test_a_category_change_is_not_a_scope_change() -> None:
    """A tag action proposes nothing, and equal scopes can still differ."""
    assert not proposed(TagAction.model_validate({"type": "tag", "tags": ["t"]}), -1)
    action = ClassifyAction.model_validate({
        "type": "classify",
        "category_code": "casa",
        "tags": [],
    })
    assert proposed(action, -1)[0]["scope_code"] == ""
    current: list[dict[str, object]] = [{"scope_code": "joint", "category_code": "varias"}]
    draft: list[dict[str, object]] = [{"scope_code": "joint", "category_code": "casa", "note": 1}]
    assert scope_changed(current, draft) is False
    assert differs(current, draft) is True
    mixed = [{"scope_code": 1, "category_code": "casa"}]
    assert differs(mixed, draft) is True


def test_a_cursor_pages_the_sample() -> None:
    """A missing cursor, a hit, and a page that ends."""
    token = uuid4()
    items: list[dict[str, object]] = [{"id": str(token)}, {"id": "b"}]
    assert _after(items, None) == 0
    assert _after(items, uuid4()) == 0
    assert _after(items, token) == 1
    page, nxt = _page(items, 1, None)
    assert page == [{"id": str(token)}]
    assert nxt == str(token)
    only: list[dict[str, object]] = [{"id": str(token)}]
    last, done = _page(only, 1, token)
    assert last == []
    assert done is None


def test_a_batch_id_must_be_a_uuid() -> None:
    """A missing, numeric, or malformed id is not a batch."""
    assert batch_of({}) is None
    assert batch_of({"batch_id": 1}) is None
    assert batch_of({"batch_id": "later"}) is None
    assert batch_of({"batch_id": "00000000-0000-4000-8000-000000000099"}) is not None


def test_a_staged_document_can_be_incomplete() -> None:
    """A proposal with no parts, and a line the pipeline cannot read."""
    bare = ImportRow(id=uuid4(), parsed={"merchant_key": "loja", "amount_minor": 5})
    assert _from_row(bare)["several_parts"] is False
    bare.proposal = {"allocations": [{"category_code": "casa", "subcategory_code": "extra"}]}
    assert _proposal_part(bare)["subcategory_code"] == "extra"
    account = Account(id=uuid4(), kind="checking")
    assert _line(bare, account, "joint") is None
    bare.parsed = _staged("2024-01-02")
    bare.parsed["txn_type"] = "nope"
    assert _line(bare, account, "joint") is None
    bare.parsed["txn_type"] = "purchase"
    assert _line(bare, account, "joint") is not None
    paid = AllocationDraft(
        scope_code="joint",
        category_code="casa",
        amount_minor=-1,
        source=AllocationSource.RULE,
        beneficiary_id=uuid4(),
    )
    assert _part(paid)["beneficiary_id"] == str(paid.beneficiary_id)


def test_empty_windows_load_nothing(account: tuple[object, str]) -> None:
    """No ids, a future date, and an unknown account stay empty."""
    assert account[1]
    with _db() as db:
        assert not current_parts(db, [])
        assert linked_ids(db, []) == set()
        future, cut = load_rows(db, date(2099, 1, 1), [uuid4()])
        assert future == []
        assert cut is False
        _rows, open_cut = load_rows(db, None, None)
        assert open_cut is False


def _staged(value: str) -> dict[str, object]:
    """One parsed document.

    Returns:
        The fields a staged row stores.
    """
    return {
        "description_norm": "compra loja teste",
        "merchant_key": "loja teste",
        "txn_type": "purchase",
        "value_date": value,
        "amount_minor": -10,
    }


def _trace(winner: str, matched: bool) -> RuleResult:
    """A draft followed by another matching rule.

    Returns:
        The result.
    """
    trace = (RuleTrace("draft", matched, ()), RuleTrace("later", True, ()))
    return RuleResult(winner, 1, None, (), (), trace)
