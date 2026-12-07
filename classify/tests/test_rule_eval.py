"""Compiled rules agree with a plain walk. Nothing is registered."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moneta_classify.rule_eval import SourceRule, compile_ruleset, evaluate
from moneta_classify.rule_reference import interpret
from moneta_classify.rule_samples import CLASSIFY, FOOD, all_group, sample_line
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.rule_actions import SplitAction, TagAction
from moneta_contracts.rules import parse_match


def test_the_earlier_priority_decides_and_tags_still_apply() -> None:
    """A later classify loses, and tag rules on either side still contribute."""
    rules = (
        SourceRule("late", 20, FOOD, all_group(("merchant", "equals", "LOJA TESTE"))),
        SourceRule(
            "tags",
            5,
            TagAction(type="tag", tags=["viagem"]),
            all_group(("sign", "is", "debit")),
        ),
        SourceRule("early", 10, CLASSIFY, all_group(("merchant", "equals", "loja teste"))),
    )
    result = evaluate(compile_ruleset(rules), sample_line("COMPRA LOJA TESTE"), explain=True)
    assert result.decided_by == "early"
    assert result.version == 1
    assert result.action == CLASSIFY
    assert result.tag_rules == ("tags",)
    assert result.tags == ("viagem",)
    assert result.trace is not None
    assert [item.rule_id for item in result.trace] == ["tags", "early", "late"]


def test_a_split_decides_and_a_later_classify_does_not() -> None:
    """The first decisive action wins, and an explanation can be omitted."""
    split = SplitAction(type="split", template_id="00000000-0000-4000-8000-000000000001")
    rules = (
        SourceRule("parts", 1, split, all_group(("amount", "eq", 100))),
        SourceRule("late", 2, CLASSIFY, all_group(("sign", "is", "debit"))),
        SourceRule("off", 0, FOOD, all_group(("sign", "is", "debit")), active=False),
    )
    quiet = evaluate(compile_ruleset(rules), sample_line("COMPRA LOJA TESTE", amount=-100))
    assert quiet.decided_by == "parts"
    assert quiet.action == split
    assert quiet.trace is None


def test_text_amount_and_groups_match() -> None:
    """Folding, absolute amounts, any, and not follow the tree."""
    tree = {
        "all": [
            {"field": "description", "op": "contains", "value": "Loja"},
            {"field": "amount", "op": "eq", "value": 100},
            {
                "any": [
                    {"field": "description", "op": "starts_with", "value": "COMPRA"},
                    {"field": "description", "op": "ends_with", "value": "OUTRA"},
                ]
            },
            {"not": {"field": "merchant", "op": "equals", "value": "OUTRA"}},
        ]
    }
    line = sample_line("Compra Loja Teste", amount=-100)
    result = evaluate(compile_ruleset((SourceRule("one", 1, CLASSIFY, tree),)), line, explain=True)
    assert not interpret(tree, line)
    assert result.trace is not None
    assert result.trace[0].failed == ()
    assert result.trace[0].matched is True


def test_a_miss_names_the_failed_leaf() -> None:
    """A failed all-group names the leaf, and in-lists use the folded text."""
    tree = {
        "all": [
            {"field": "description", "op": "in", "value": ["LOJA TESTE", "OUTRA"]},
            {"field": "description", "op": "regex", "value": "LOJA"},
        ]
    }
    line = sample_line("SEM CORRESPONDENCIA")
    compiled = evaluate(
        compile_ruleset((SourceRule("one", 1, CLASSIFY, tree),)),
        line,
        explain=True,
    )
    assert interpret(tree, line) == ("/match/all/0", "/match/all/1")
    assert compiled.trace is not None
    assert compiled.trace[0].failed == ("/match/all/0", "/match/all/1")
    assert compiled.decided_by is None


def test_an_invalid_regex_is_rejected() -> None:
    """RE2 rejects the pattern while naming the value pointer."""
    tree = {"all": [{"field": "description", "op": "regex", "value": "("}]}
    parse_match(tree)
    with pytest.raises(ContractInvalid) as caught:
        compile_ruleset((SourceRule("bad", 1, CLASSIFY, tree),))
    assert caught.value.errors[0].code == "invalid_regex"
    assert caught.value.errors[0].pointer == "/match/all/0/value"


@given(st.data())
def test_compiled_rules_agree_with_the_reference(data: st.DataObject) -> None:
    """Random trees fail the same leaves in the compiler and the reference walk."""
    tree = data.draw(_tree())
    description = data.draw(st.from_regex(r"[A-Z]{1,8}", fullmatch=True))
    line = sample_line(description, amount=data.draw(st.integers(-200, 200)))
    explained = evaluate(
        compile_ruleset((SourceRule("one", 1, CLASSIFY, tree),)),
        line,
        explain=True,
    )
    assert explained.trace is not None
    assert explained.trace[0].failed == interpret(tree, line)


def _tree() -> st.SearchStrategy[dict[str, object]]:
    """Build a small all-group of safe leaves.

    Returns:
        The strategy.
    """
    text = st.fixed_dictionaries({
        "field": st.just("description"),
        "op": st.sampled_from(["equals", "contains", "starts_with", "ends_with", "regex"]),
        "value": st.from_regex(r"[A-Z]{1,6}", fullmatch=True),
    })
    amount = st.fixed_dictionaries({
        "field": st.just("amount"),
        "op": st.sampled_from(["eq", "lt", "lte", "gt", "gte"]),
        "value": st.integers(0, 200),
    })
    sign = st.fixed_dictionaries({
        "field": st.just("sign"),
        "op": st.just("is"),
        "value": st.sampled_from(["debit", "credit"]),
    })
    leaves = st.lists(st.one_of(text, amount, sign), min_size=1, max_size=3)
    return st.fixed_dictionaries({"all": leaves})
