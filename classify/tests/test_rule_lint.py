"""Each lint code, including the age and rate edges. Nothing is registered."""

from datetime import date

from moneta_classify.rule_eval import SourceRule, compile_ruleset
from moneta_classify.rule_facts import LintFacts, LintFinding, LintWindow, ObservedLine
from moneta_classify.rule_lint import lint_rules
from moneta_classify.rule_samples import all_group, sample_line
from moneta_contracts.rule_actions import ClassifyAction, SplitAction, TagAction

_AS_OF = date(2024, 6, 15)
_WINDOW = LintWindow(_AS_OF, date(2023, 6, 15), date(2022, 6, 15))
_OLD = date(2024, 1, 1)
_LEAF = ("merchant", "equals", "LOJA TESTE")


def _facts(
    created: dict[str, date] | None = None,
    hits: dict[str, int] | None = None,
    overridden: dict[str, int] | None = None,
    archived: frozenset[str] = frozenset(),
) -> LintFacts:
    """Build facts with the fixed windows.

    Returns:
        The facts.
    """
    return LintFacts(_WINDOW, created or {}, hits or {}, overridden or {}, archived)


def _rule(
    rule_id: str,
    priority: int,
    category: str,
    leaf: tuple[str, str, object] = _LEAF,
) -> SourceRule:
    """A classify rule for one merchant.

    Returns:
        The source rule.
    """
    action = ClassifyAction(type="classify", scope_code="joint", category_code=category)
    return SourceRule(rule_id, priority, action, all_group(leaf))


def _codes(found: tuple[LintFinding, ...]) -> set[tuple[str, str]]:
    """Index findings by rule and code.

    Returns:
        The pairs.
    """
    return {(item.rule_id, item.code) for item in found}


def test_a_shadowed_rule_with_the_same_outcome_is_unreachable() -> None:
    """A later rule that never decides is unreachable and is not a conflict."""
    rules = compile_ruleset((_rule("early", 10, "casa"), _rule("late", 20, "casa")))
    lines = (ObservedLine(sample_line("COMPRA LOJA TESTE"), "casa"),)
    codes = _codes(lint_rules(rules, lines, _facts()))
    assert ("late", "unreachable") in codes
    assert ("early", "unreachable") not in codes
    assert ("late", "conflict") not in codes


def test_a_different_outcome_conflicts() -> None:
    """The later rule names the earlier rule that took the line."""
    rules = compile_ruleset((_rule("early", 10, "casa"), _rule("late", 20, "comida")))
    lines = (ObservedLine(sample_line("COMPRA LOJA TESTE"), "casa"),)
    conflict = [item for item in lint_rules(rules, lines, _facts()) if item.code == "conflict"]
    assert len(conflict) == 1
    assert conflict[0].rule_id == "late"
    assert conflict[0].detail == ("early",)


def test_never_matched_needs_more_than_thirty_days() -> None:
    """Thirty days is not older. Thirty-one days with no match is."""
    leaf = ("merchant", "equals", "OUTRA")
    rules = compile_ruleset((_rule("quiet", 10, "casa", leaf),))
    exact = _facts(created={"quiet": date(2024, 5, 16)})
    older = _facts(created={"quiet": date(2024, 5, 15)})
    assert not lint_rules(rules, (), exact)
    assert lint_rules(rules, (), older) == (LintFinding("never_matched", "quiet", ()),)


def test_a_match_in_the_year_is_not_never_matched() -> None:
    """One match in twelve months keeps an old rule."""
    rules = compile_ruleset((_rule("old", 10, "casa"),))
    lines = (ObservedLine(sample_line("COMPRA LOJA TESTE"), "casa"),)
    codes = _codes(lint_rules(rules, lines, _facts(created={"old": _OLD})))
    assert ("old", "never_matched") not in codes


def test_override_rate_edges() -> None:
    """Five hits and one fifth changed is the floor. Four hits is not."""
    rules = compile_ruleset((_rule("one", 10, "casa"),))

    def run(hits: int, changed: int) -> tuple[LintFinding, ...]:
        return lint_rules(rules, (), _facts(hits={"one": hits}, overridden={"one": changed}))

    assert not run(4, 4)
    assert not run(5, 0)
    assert not run(6, 1)
    assert run(5, 1) == (LintFinding("high_override", "one", ()),)


def _observed(alvo: bool, index: int) -> ObservedLine:
    """One line that either is the target or is not.

    Returns:
        The line.
    """
    text = "ALVO" if alvo else f"OUTRA {index}"
    return ObservedLine(sample_line(text), "casa")


def test_broad_match_is_strictly_over_ten_percent() -> None:
    """Ten percent does not qualify. Two of ten does."""
    leaf = ("description", "equals", "ALVO")
    rules = compile_ruleset((_rule("one", 10, "casa", leaf),))
    one = tuple(_observed(index == 0, index) for index in range(10))
    two = tuple(_observed(index < 2, index) for index in range(10))
    assert ("one", "broad_match") not in _codes(lint_rules(rules, one, _facts()))
    assert ("one", "broad_match") in _codes(lint_rules(rules, two, _facts()))


def test_an_archived_code_is_named() -> None:
    """The finding lists the archived category and not the live scope."""
    rules = compile_ruleset((_rule("one", 10, "casa"),))
    found = lint_rules(rules, (), _facts(archived=frozenset({"casa"})))
    assert found == (LintFinding("stale_reference", "one", ("casa",)),)


def test_a_tag_is_not_treated_as_a_decision() -> None:
    """Tags do not make a rule unreachable or conflicting."""
    tag = SourceRule(
        "tags",
        5,
        TagAction(type="tag", tags=["viagem"]),
        all_group(("sign", "is", "debit")),
    )
    rules = compile_ruleset((tag, _rule("early", 10, "casa")))
    lines = (ObservedLine(sample_line("COMPRA LOJA TESTE"), "casa"),)
    codes = _codes(lint_rules(rules, lines, _facts()))
    assert ("tags", "unreachable") not in codes
    assert ("tags", "conflict") not in codes


def test_a_different_template_conflicts() -> None:
    """Two split templates that match the same line conflict."""
    first = SplitAction(type="split", template_id="00000000-0000-4000-8000-000000000001")
    second = SplitAction(type="split", template_id="00000000-0000-4000-8000-000000000002")
    rules = compile_ruleset((
        SourceRule("parts", 10, first, all_group(_LEAF)),
        SourceRule("other", 20, second, all_group(_LEAF)),
    ))
    lines = (ObservedLine(sample_line("COMPRA LOJA TESTE"), "split"),)
    conflict = [item for item in lint_rules(rules, lines, _facts()) if item.code == "conflict"]
    assert len(conflict) == 1
    assert conflict[0].detail == ("parts",)


def test_a_subcategory_and_a_tag_name_archived_codes() -> None:
    """An omitted scope is skipped. A tag action names its tags."""
    action = ClassifyAction(
        type="classify",
        category_code="casa",
        subcategory_code="imi",
        tags=["viagem"],
    )
    tag = SourceRule(
        "tags",
        20,
        TagAction(type="tag", tags=["viagem"]),
        all_group(("sign", "is", "credit")),
    )
    rules = compile_ruleset((SourceRule("one", 10, action, all_group(_LEAF)), tag))
    found = lint_rules(rules, (), _facts(archived=frozenset({"imi", "viagem"})))
    named = {item.rule_id: item.detail for item in found if item.code == "stale_reference"}
    assert named["one"] == ("viagem", "imi")
    assert named["tags"] == ("viagem",)


def test_an_archived_template_is_named() -> None:
    """A split action names its template id."""
    template = "00000000-0000-4000-8000-000000000001"
    action = SplitAction(type="split", template_id=template)
    rules = compile_ruleset((SourceRule("parts", 10, action, all_group(_LEAF)),))
    found = lint_rules(rules, (), _facts(archived=frozenset({template})))
    assert found == (LintFinding("stale_reference", "parts", (template,)),)
