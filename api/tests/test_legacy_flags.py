"""Flag parsing for the legacy dry run."""

from datetime import date

import pytest

from moneta.migration.command import _args, _refuse
from moneta.migration.dry_run import Outcome


def test_a_refusal_prints_names_only_when_asked(capsys: pytest.CaptureFixture[str]) -> None:
    """The names are workbook text, so the count stands alone by default."""
    refused = Outcome(0, 0, 0, 0, "unknown_category", ("Despesas Fantasma",))
    _refuse(refused, False)
    assert capsys.readouterr().err == "unknown_category 1\n"
    _refuse(refused, True)
    assert "unknown_category Despesas Fantasma" in capsys.readouterr().err


def test_cutoff_and_member_flags_are_parsed() -> None:
    """A cutoff and a member name are kept, and a dry-run flag is accepted."""
    parsed = _args((
        "book.xlsx",
        "--dry-run",
        "--cutoff",
        "2024-01-01",
        "--member",
        "Isolada - A=Ada",
    ))
    plain = _args(("book.xlsx",))
    assert parsed is not None
    assert parsed.cutoff == date(2024, 1, 1)
    assert parsed.members["Isolada - A"] == "Ada"
    assert plain is not None
    assert plain.cutoff is None


def test_a_bad_day_or_flag_is_refused() -> None:
    """A missing command, a bad day, and a dangling cutoff are refused."""
    assert _args(()) is None
    assert _args(("--cutoff", "2024-01-01")) is None
    assert _args(("book.xlsx", "--cutoff", "yesterday")) is None
    assert _args(("book.xlsx", "--cutoff")) is None


def test_a_bad_member_flag_is_refused() -> None:
    """A member flag needs both a label and a name."""
    assert _args(("book.xlsx", "--member", "nolabel")) is None
    assert _args(("book.xlsx", "--member", "=Ada")) is None
    assert _args(("book.xlsx", "--member", "Isolada - A=")) is None
    assert _args(("book.xlsx", "--bogus", "1")) is None


def test_apply_and_user_flags_are_parsed() -> None:
    """An apply flag keeps the user, and a blank user is refused."""
    parsed = _args(("book.xlsx", "--apply", "--user", "ada"))
    assert parsed is not None
    assert parsed.apply is True
    assert parsed.user == "ada"
    assert _args(("book.xlsx", "--user", "  ")) is None
