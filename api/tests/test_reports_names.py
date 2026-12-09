"""Legacy columns and unknown members stay out of a share."""

from datetime import date
from uuid import uuid4

from auth_support import database
from moneta.reports.ledger import _legacy, _strings, personal_code, share_bp


def test_only_old_expense_columns_are_legacy() -> None:
    """Health and an unknown name stay out of legacy mode."""
    assert _legacy(None) is False
    assert _legacy("Nope") is False
    assert _legacy("Despesas Saúde") is False
    assert _legacy("Despesas Casa") is True
    assert not _strings("nope")
    assert _strings({"pt-PT": "Casa", "en": 1}) == {"pt-PT": "Casa"}


def test_an_unknown_member_has_no_share() -> None:
    """A member id that is not stored has no scope and no share."""
    with database() as db:
        assert personal_code(db, uuid4()) is None
        assert share_bp(db, uuid4(), date(2099, 3, 31)) == 0
