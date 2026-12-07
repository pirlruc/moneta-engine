"""Date and account facts agree in both walks."""

from moneta_classify.rule_eval import SourceRule, compile_ruleset, evaluate
from moneta_classify.rule_reference import interpret
from moneta_classify.rule_samples import ACCOUNT, CLASSIFY, group, sample_line


def test_dates_currency_and_account_facts() -> None:
    """Day, date, currency, account, kind, and type leaves agree."""
    tree = group((
        ("day_of_month", "between", [10, 20]),
        ("value_date", "between", ["2024-01-01", "2024-01-31"]),
        ("value_date", "gte", "2024-01-01"),
        ("original_currency", "is_set", None),
        ("account", "in", [ACCOUNT]),
        ("account_kind", "in", ["checking"]),
        ("txn_type", "in", ["purchase"]),
        ("amount", "between", [50, 150]),
        ("amount", "lte", 100),
        ("amount", "lt", 200),
        ("amount", "gt", 10),
        ("amount", "gte", 100),
    ))
    line = sample_line("COMPRA LOJA TESTE", amount=-100, currency="USD")
    result = evaluate(compile_ruleset((SourceRule("one", 1, CLASSIFY, tree),)), line)
    assert not interpret(tree, line)
    assert result.decided_by == "one"


def test_an_absent_currency_and_a_late_date_fail() -> None:
    """is_not_set matches a missing currency, and lte rejects a later date."""
    present = group((("original_currency", "is_not_set", None),))
    late = group((("value_date", "lte", "2024-01-01"),))
    currency = group((("original_currency", "in", ["EUR"]),))
    line = sample_line("COMPRA LOJA TESTE", currency="USD")
    plain = sample_line("COMPRA LOJA TESTE")
    decided = evaluate(compile_ruleset((SourceRule("one", 1, CLASSIFY, present),)), plain)
    assert not interpret(present, plain)
    assert decided.decided_by == "one"
    assert interpret(late, line) == ("/match/all/0",)
    assert interpret(currency, plain) == ("/match/all/0",)


def test_a_failed_any_and_a_failed_negation() -> None:
    """Every alternative can fail, and a matching child makes not fail."""
    line = sample_line("COMPRA LOJA TESTE")
    either = {
        "any": [
            {"field": "description", "op": "equals", "value": "AAA"},
            {"field": "description", "op": "equals", "value": "BBB"},
        ]
    }
    negated = {"not": {"field": "description", "op": "contains", "value": "LOJA"}}
    currency = group((("original_currency", "in", ["USD"]),))
    assert interpret(either, line) == ("/match/any/0", "/match/any/1")
    assert interpret(negated, line) == ("/match/not",)
    assert not interpret(currency, sample_line("COMPRA LOJA TESTE", currency="USD"))
