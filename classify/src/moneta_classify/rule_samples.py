"""Synthetic lines and actions for the rule evaluator tests."""

from datetime import date

from moneta_classify.rule_line import LineAccount, LineText, RuleLine
from moneta_contracts.rule_actions import ClassifyAction

ACCOUNT = "00000000-0000-4000-8000-000000000002"
CLASSIFY = ClassifyAction(
    type="classify",
    scope_code="joint",
    category_code="casa",
    tags=["viagem"],
)
FOOD = ClassifyAction(type="classify", scope_code="personal", category_code="comida")


def all_group(leaf: tuple[str, str, object]) -> dict[str, object]:
    """Wrap one leaf in an all-group.

    Returns:
        The tree.
    """
    return group((leaf,))


def group(leaves: tuple[tuple[str, str, object], ...]) -> dict[str, object]:
    """Wrap leaves in an all-group.

    Returns:
        The tree.
    """
    found = [{"field": field, "op": op, "value": value} for field, op, value in leaves]
    return {"all": found}


def sample_line(
    description: str,
    amount: int = -100,
    currency: str | None = None,
    merchant: str = "LOJA TESTE",
    when: date = date(2024, 1, 15),
) -> RuleLine:
    """Build a synthetic line.

    Returns:
        The line.
    """
    return RuleLine(
        LineText(description, merchant),
        LineAccount(ACCOUNT, "checking", "purchase"),
        "debit",
        amount,
        currency,
        when,
    )
