"""Normalization is stable under repetition."""

from hypothesis import given
from hypothesis import strategies as st

from moneta_ingest.fingerprint import normalize_lines
from moneta_ingest.normalize import description_norm
from moneta_ingest.synthetic import synthetic_line


@given(st.text(max_size=80))
def test_folding_is_idempotent(text: str) -> None:
    """Folding a description twice does not change it again."""
    folded = description_norm(text)
    assert description_norm(folded) == folded


@given(st.integers(min_value=-1_000_000, max_value=1_000_000))
def test_a_line_normalizes_twice_to_the_same_digest(amount: int) -> None:
    """The fingerprint does not depend on which call computed it."""
    line = synthetic_line(1, amount % 4, amount)
    first = normalize_lines("acct", [line])[0]
    second = normalize_lines("acct", [line])[0]
    assert first.fingerprint == second.fingerprint
    assert len(first.merchant_key.split()) <= 3
