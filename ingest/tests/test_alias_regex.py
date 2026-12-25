"""A saved alias pattern is written by a person, so it runs without backtracking."""

from moneta_contracts.enums import TxnType
from moneta_ingest.normalize import Alias, merchant_key


def test_a_saved_regex_runs_without_backtracking() -> None:
    """A construct that needs backtracking never matches."""
    alias = Alias(r"(A)\1", is_regex=True, canonical="NO", priority=1)
    key, _reference = merchant_key("COMPRA AA LOJA", TxnType.PURCHASE, -1, (alias,))
    assert key == "AA LOJA"
