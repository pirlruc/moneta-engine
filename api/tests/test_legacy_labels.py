"""Frequent, trip, and rare legacy details become mappings."""

from sqlalchemy.orm import Session

from legacy_support import (
    curated_rows,
    dated_book,
    mapping,
    names,
    share_count,
    subcategory_of,
    tag_of,
)
from moneta.migration.dry_run import dry_run
from moneta_ingest.legacy_workbook import read

pytest_plugins = ("legacy_support",)


def test_five_details_become_a_subcategory(session: Session) -> None:
    """A detail used five times is stored as a subcategory and stays unapplied."""
    outcome = dry_run(session, read(dated_book(curated_rows())), names(), None)
    mapped = mapping(session, "TIPO TESTE")
    assert outcome.labels == 4
    assert subcategory_of(session, mapped).code == "tipo_teste"
    assert not mapped.tag_ids
    assert mapped.applied is False


def test_a_repeated_place_reuses_that_subcategory(session: Session) -> None:
    """The place is a trip tag and the detail subcategory is the frequent one."""
    dry_run(session, read(dated_book(curated_rows())), names(), None)
    mapped = mapping(session, "GRUPO TESTE - TIPO TESTE")
    tag = tag_of(session, mapped)
    assert subcategory_of(session, mapped).code == "tipo_teste"
    assert tag.name == "GRUPO TESTE"
    assert tag.kind == "trip"


def test_rare_details_share_outros(session: Session) -> None:
    """Two rare details use one Outros subcategory and each keeps a tag."""
    dry_run(session, read(dated_book(curated_rows())), names(), None)
    rare = mapping(session, "RARO TESTE")
    other = mapping(session, "UNICO TESTE")
    assert subcategory_of(session, rare).label["en"] == "Other"
    assert rare.subcategory_id == other.subcategory_id
    assert rare.tag_ids != other.tag_ids


def test_a_second_run_keeps_an_edited_mapping(session: Session) -> None:
    """The second run does not put back a subcategory the person cleared."""
    book = read(dated_book(curated_rows()))
    dry_run(session, book, names(), None)
    mapped = mapping(session, "RARO TESTE")
    mapped.subcategory_id = None
    mapped.tag_ids = []
    session.flush()
    shares = share_count(session)
    dry_run(session, book, names(), None)
    assert mapped.subcategory_id is None
    assert not mapped.tag_ids
    assert share_count(session) == shares
