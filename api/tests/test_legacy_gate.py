"""Unknown names write nothing. The cutoff is only a count."""

from datetime import date

from sqlalchemy.orm import Session

from legacy_support import (
    conta_book,
    curated_rows,
    dated_book,
    ledger_ids,
    line,
    mapping,
    movement_book,
    names,
    rare_maps,
)
from moneta.migration.dry_run import dry_run
from moneta_ingest.legacy_workbook import read

pytest_plugins = ("legacy_support",)


def test_rows_after_the_cutoff_are_counted(session: Session) -> None:
    """The cutoff counts bank rows and does not drop their labels."""
    early = (
        "01-01-2024",
        "01-01-2024",
        "COMPRA LOJA TESTE",
        -1.5,
        "Conjunta",
        "Despesas Casa",
        "RARO TESTE",
    )
    outcome = dry_run(session, read(conta_book((line("RARO TESTE"), early))), {}, date(2024, 1, 1))
    assert outcome.held_back == 1
    assert outcome.labels == 1


def test_spend_tables_are_part_of_the_category_check(session: Session) -> None:
    """A card category is checked, and a blank cash category is ignored."""
    cash = (("05-01-2024", "COMPRA LOJA TESTE", 1, None),)
    card = (("06-01-2024", "COMPRA LOJA TESTE", -1.5, "Despesas Casa", "07-01-2024"),)
    book = read(movement_book((line("RARO TESTE"),), cash, card))
    outcome = dry_run(session, book, {}, None)
    assert outcome.code is None
    assert mapping(session, "RARO TESTE").applied is False


def test_an_unknown_category_writes_nothing(session: Session) -> None:
    """The run stops before any scope or mapping is stored."""
    before = ledger_ids(session)
    book = read(conta_book((line("RARO TESTE", category="Despesas Fantasma"),)))
    outcome = dry_run(session, book, {}, None)
    assert outcome.code == "unknown_category"
    assert outcome.names == ("Despesas Fantasma",)
    assert ledger_ids(session) == before
    assert rare_maps(session) == 0


def test_an_unknown_scope_writes_nothing(session: Session) -> None:
    """A scope that is neither joint nor personal stores nothing."""
    book = read(conta_book((line("RARO TESTE", scope="Ambito teste"),)))
    outcome = dry_run(session, book, {}, None)
    assert outcome.code == "unknown_scope"
    assert outcome.names == ("Ambito teste",)
    assert rare_maps(session) == 0


def test_a_dry_run_does_not_register_a_line(session: Session) -> None:
    """Ledger tables are unchanged after the map is stored."""
    before = ledger_ids(session)
    dry_run(session, read(dated_book(curated_rows())), names(), None)
    assert ledger_ids(session) == before
