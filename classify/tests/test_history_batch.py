"""History inside a batch: grouped once, and no line proposes itself."""

from datetime import date

from moneta_classify.history import index_past, match_history
from moneta_classify.history_types import HistoryQuery, PastLine, PastPart

_DAY = date(2023, 1, 1)
_CASA = PastPart("joint", "casa", None, -1000)


def test_the_scored_line_does_not_vote() -> None:
    """The line named by the query is left out, and no name excludes nothing."""
    past = tuple(PastLine("LOJA TESTE", "debit", _DAY, (_CASA,), str(n)) for n in range(3))
    assert match_history(HistoryQuery("LOJA TESTE", "debit", -1000, _DAY, "0"), past) is None
    assert match_history(HistoryQuery("LOJA TESTE", "debit", -1000, _DAY), past) is not None


def test_the_past_is_grouped_by_merchant_and_sign() -> None:
    """A batch reads only the lines of its own merchant."""
    mine = PastLine("LOJA TESTE", "debit", _DAY, (_CASA,))
    other = PastLine("OUTRA LOJA", "debit", _DAY, (_CASA,))
    assert index_past((mine, other, mine)) == {
        ("LOJA TESTE", "debit"): (mine, mine),
        ("OUTRA LOJA", "debit"): (other,),
    }
