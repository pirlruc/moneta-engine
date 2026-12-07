"""Suggestion thresholds. Four lines and 94.9 percent stay quiet."""

from datetime import date

from moneta_classify.rule_eval import SourceRule, compile_ruleset
from moneta_classify.rule_facts import ObservedLine, SuggestFacts, Suggestion
from moneta_classify.rule_samples import all_group, sample_line
from moneta_classify.rule_suggest import suggest_rules
from moneta_contracts.rule_actions import ClassifyAction

_AS_OF = date(2024, 6, 15)
_FACTS = SuggestFacts(_AS_OF.replace(year=2023), _AS_OF, frozenset(), {})
_PAIR = ("LOJA TESTE", "debit")


def _lines(same: int, other: int = 0) -> tuple[ObservedLine, ...]:
    """Repeat one shape, then another.

    Returns:
        The lines.
    """
    kept = tuple(ObservedLine(sample_line("COMPRA LOJA TESTE"), "casa") for _ in range(same))
    rest = tuple(ObservedLine(sample_line("COMPRA LOJA TESTE"), "comida") for _ in range(other))
    return kept + rest


def test_five_identical_lines_are_suggested() -> None:
    """Five lines that share a shape clear both floors."""
    found = suggest_rules(compile_ruleset(()), _lines(5), _FACTS)
    assert found == (Suggestion("LOJA TESTE", "debit", "casa", 5, 10000),)


def test_four_lines_are_not_suggested() -> None:
    """Four lines are under the support floor even when they all agree."""
    assert not suggest_rules(compile_ruleset(()), _lines(4), _FACTS)


def test_ninety_five_percent_is_the_floor() -> None:
    """949 of 1000 is 94.9 percent. 950 of 1000 is the floor."""
    under = suggest_rules(compile_ruleset(()), _lines(949, 51), _FACTS)
    exact = suggest_rules(compile_ruleset(()), _lines(950, 50), _FACTS)
    assert not under
    assert exact == (Suggestion("LOJA TESTE", "debit", "casa", 950, 9500),)


def test_a_matching_rule_suppresses_the_suggestion() -> None:
    """An active classify rule already covers the merchant."""
    action = ClassifyAction(type="classify", scope_code="joint", category_code="casa")
    rule = SourceRule("one", 1, action, all_group(("merchant", "equals", "LOJA TESTE")))
    found = suggest_rules(compile_ruleset((rule,)), _lines(5), _FACTS)
    assert not found


def test_dismissed_and_open_snooze_are_skipped() -> None:
    """A dismissal sticks. A snooze lasts until its date."""
    lines = _lines(5)
    dismissed = SuggestFacts(_FACTS.since, _AS_OF, frozenset({_PAIR}), {})
    snoozed = SuggestFacts(_FACTS.since, _AS_OF, frozenset(), {_PAIR: date(2024, 7, 1)})
    ended = SuggestFacts(_FACTS.since, _AS_OF, frozenset(), {_PAIR: _AS_OF})
    assert not suggest_rules(compile_ruleset(()), lines, dismissed)
    assert not suggest_rules(compile_ruleset(()), lines, snoozed)
    assert suggest_rules(compile_ruleset(()), lines, ended) == (
        Suggestion("LOJA TESTE", "debit", "casa", 5, 10000),
    )


def test_lines_before_the_window_do_not_count() -> None:
    """History older than the window is ignored."""
    aged = sample_line("COMPRA LOJA TESTE", when=date(2020, 1, 1))
    old = tuple(ObservedLine(aged, "casa") for _ in range(5))
    assert not suggest_rules(compile_ruleset(()), old, _FACTS)
