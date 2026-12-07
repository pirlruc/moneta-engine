"""Feature columns stay independent of the fitted model."""

from datetime import date
from decimal import Decimal

from moneta_classify.features import (
    Sample,
    SampleLabel,
    SampleText,
    day_bin,
    label_for,
    prepare,
    project,
)


def _sample(amount: int, subcategory: str | None = None, day: int = 15) -> Sample:
    """One confirmed allocation."""
    return Sample(
        text=SampleText("COMPRA LOJA TESTE", "LOJA TESTE", "purchase", "acct_teste", "debit"),
        label=SampleLabel("joint", "casa", subcategory),
        amount_minor=amount,
        value_date=date(2024, 3, day),
        weight=Decimal("1"),
    )


def test_day_bins_follow_the_four_bands() -> None:
    """Days 1–5, 6–10, 11–20, and 21–31 are the four bins."""
    assert day_bin(5) == "d01"
    assert day_bin(6) == "d06"
    assert day_bin(10) == "d06"
    assert day_bin(11) == "d11"
    assert day_bin(20) == "d11"
    assert day_bin(21) == "d21"


def test_amount_token_needs_three_occurrences() -> None:
    """An amount seen twice stays AMT_OTHER. A third sighting earns a token."""
    twice = prepare((_sample(-1000), _sample(-1000)))
    assert twice.rows[0].codes.amount_token == "AMT_" + "OTHER"
    thrice = prepare((_sample(-1000), _sample(-1000), _sample(-1000), _sample(-50)))
    assert thrice.rows[0].codes.amount_token == "AMT_" + "1000"
    assert thrice.rows[3].codes.amount_token == "AMT_" + "OTHER"
    projected = project((_sample(-50),), thrice)
    assert projected[0].codes.amount_token == "AMT_" + "OTHER"


def test_rare_subcategories_collapse() -> None:
    """Five samples keep a subcategory. Four become the category catch-all."""
    kept = frozenset({"imi"})
    assert label_for("casa", "imi", kept) == "casa|imi"
    assert label_for("casa", None, kept) == "casa|*"
    assert label_for("casa", "renda", kept) == "casa|*"
    rare = prepare(tuple(_sample(-1000, "imi") for _ in range(4)))
    assert rare.labels == ("casa|*",) * 4
    common = prepare(tuple(_sample(-1000, "imi") for _ in range(5)))
    assert common.labels == ("casa|imi",) * 5


def test_edges_are_non_decreasing() -> None:
    """Quantile edges never run backwards, and an empty input has one edge."""
    prepared = prepare(tuple(_sample(-(index + 1) * 100) for index in range(12)))
    assert list(prepared.edges) == sorted(prepared.edges)
    assert prepare(()).edges == (0.0,)
