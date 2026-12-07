"""Synthetic confirmed lines for the model tests. Nothing here is registered."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moneta_classify.features import Sample, SampleLabel, SampleText
from moneta_classify.history_types import PastLine, PastPart


@dataclass(frozen=True)
class SampleChoice:
    """Optional overrides for one synthetic line."""

    subcategory: str | None = None
    text: str | None = None
    amount: int | None = None


def sample_line(
    merchant: str,
    scope: str,
    category: str,
    when: date,
    choice: SampleChoice | None = None,
) -> Sample:
    """Build one confirmed allocation from a merchant and a category.

    Returns:
        A sample the model can train on.
    """
    chosen = choice or SampleChoice()
    amount = _amount(category, chosen.amount)
    text = _text(category, chosen.text)
    return Sample(
        text=SampleText(text, merchant, "purchase", "acct_teste", "debit"),
        label=SampleLabel(scope, category, chosen.subcategory),
        amount_minor=amount,
        value_date=when,
        weight=Decimal("1"),
    )


def past_line(sample: Sample) -> PastLine:
    """Return the confirmed line a sample would have come from.

    Returns:
        A one-part history line.
    """
    part = PastPart(
        sample.label.scope_code,
        sample.label.category_code,
        sample.label.subcategory_code,
        sample.amount_minor,
    )
    return PastLine(sample.text.merchant_key, sample.text.sign, sample.value_date, (part,))


def repeated_samples() -> tuple[Sample, ...]:
    """Return enough repeated rows for the character vectorizer.

    Returns:
        Four casa lines and four comida lines.
    """
    when = date(2024, 1, 15)
    casa = tuple(sample_line("LOJA CASA", "joint", "casa", when) for _ in range(4))
    comida = tuple(sample_line("LOJA COMIDA", "personal", "comida", when) for _ in range(4))
    return casa + comida


def year_samples() -> tuple[Sample, ...]:
    """Return two merchants across a year, plus one unseen merchant in December.

    Returns:
        The synthetic year.
    """
    rows: list[Sample] = []
    for month in range(1, 13):
        when = date(2024, month, 15)
        for _ in range(3):
            rows.extend(_pair(when))
    rows.append(sample_line("LOJA NOVA", "joint", "casa", date(2024, 12, 15)))
    return tuple(rows)


def _pair(when: date) -> tuple[Sample, Sample]:
    """Return one casa line and one comida line.

    Returns:
        The pair.
    """
    return (
        sample_line("LOJA CASA", "joint", "casa", when),
        sample_line("LOJA COMIDA", "personal", "comida", when),
    )


def _amount(category: str, override: int | None) -> int:
    """Choose the line amount.

    Returns:
        The override, or the category's usual amount.
    """
    if override is not None:
        return override
    if category == "casa":
        return -1000
    return -2500


def _text(category: str, override: str | None) -> str:
    """Choose the description.

    Returns:
        The override, or the category's usual description.
    """
    if override is not None:
        return override
    if category == "casa":
        return "COMPRA LOJA CASA TESTE"
    return "COMPRA LOJA COMIDA TESTE"
