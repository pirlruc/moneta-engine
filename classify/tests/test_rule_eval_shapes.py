"""Unvalidated trees fail closed in the reference walk."""

from moneta_classify.rule_compile import compile_tree
from moneta_classify.rule_nodes import match_node
from moneta_classify.rule_reference import interpret
from moneta_classify.rule_samples import group, sample_line


def test_malformed_nodes_do_not_match() -> None:
    """A bad pattern, date, or shape fails closed."""
    line = sample_line("COMPRA LOJA TESTE")
    broken = group((("description", "regex", "("),))
    dated = group((("value_date", "lte", "nope"),))
    amount = group((("amount", "eq", True),))
    text = group((("description", "equals", 1),))
    assert interpret(broken, line) == ("/match/all/0",)
    assert interpret(dated, line) == ("/match/all/0",)
    assert interpret(amount, line) == ("/match/all/0",)
    assert interpret(text, line) == ("/match/all/0",)


def test_an_unvalidated_group_compiles_without_children() -> None:
    """A group that is not a list of objects contributes no children."""
    line = sample_line("COMPRA LOJA TESTE")
    assert not match_node(compile_tree({"all": "no"}, "/match"), line)
    assert not interpret({"all": "no"}, line)
    assert not match_node(compile_tree({"all": [1]}, "/match"), line)
    assert not interpret({"all": [1]}, line)
    assert not match_node(compile_tree({"not": 1}, "/match"), line)
    assert not interpret({"not": 1}, line)


def test_a_bad_list_does_not_match() -> None:
    """A value that is not the expected list fails closed."""
    line = sample_line("COMPRA LOJA TESTE")
    membership = group((("description", "in", "no"),))
    span = group((("amount", "between", "no"),))
    dates = group((("value_date", "between", []),))
    short = group((("value_date", "between", ["2024-01-01"]),))
    assert interpret(membership, line) == ("/match/all/0",)
    assert interpret(span, line) == ("/match/all/0",)
    assert interpret(dates, line) == ("/match/all/0",)
    assert interpret(short, line) == ("/match/all/0",)
