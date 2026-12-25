"""Scope labels become members. An even split needs exactly two adults."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from legacy_support import conta_book, curated_rows, dated_book, line, member, names, share_count
from moneta.migration.dry_run import dry_run
from moneta.models import Scope, ScopeShare
from moneta_ingest.legacy_workbook import read
from moneta_ingest.synthetic_legacy import cashback_sheet, render, sample_workbook

pytest_plugins = ("legacy_support",)

_NOW = date(2024, 6, 1)


def test_two_adults_share_the_joint_scope_from_the_sheet_date(session: Session) -> None:
    """Exactly two personal scopes record an even split from the sheet start."""
    dry_run(session, read(dated_book(curated_rows())), names(), None)
    person = member(session, "Membro Fixturea")
    share = session.scalars(select(ScopeShare).where(ScopeShare.member_id == person.id)).one()
    assert share.share_bp == 5000
    assert share.valid_from == _NOW
    assert member(session, "Fixtureb").display_name == "Fixtureb"


def test_shares_use_the_epoch_when_the_sheet_has_no_start(session: Session) -> None:
    """Two personal rows and no scope sheet date the split at the epoch."""
    rows = (line(None, "Isolada - Fixturea"), line(None, "Isolada - Fixtureb"))
    outcome = dry_run(session, read(conta_book(rows)), {}, None)
    person = member(session, "Fixturea")
    share = session.scalars(select(ScopeShare).where(ScopeShare.member_id == person.id)).one()
    assert outcome.held_back == 0
    assert outcome.labels == 0
    assert share.valid_from == date(2000, 1, 1)


def test_one_adult_does_not_write_a_share(session: Session) -> None:
    """A single personal scope is stored and the joint split is left alone."""
    before = share_count(session)
    dry_run(session, read(sample_workbook()), {}, None)
    joint = session.scalars(select(Scope).where(Scope.code == "joint")).one()
    assert share_count(session) == before
    assert joint.legacy_label == "Conjunta"
    assert member(session, "A").kind == "adult"


def test_a_blank_detail_writes_scopes_and_no_label(session: Session) -> None:
    """A row without a detail still binds the joint scope."""
    outcome = dry_run(session, read(conta_book((line(None),))), {}, None)
    joint = session.scalars(select(Scope).where(Scope.code == "joint")).one()
    assert outcome.labels == 0
    assert outcome.scopes == 1
    assert joint.legacy_label == "Conjunta"


def test_a_workbook_without_scopes_writes_nothing(session: Session) -> None:
    """A cashback sheet has no scopes and no labels."""
    block = (("08-01-2024", "COMPRA LOJA TESTE", 1, 0.03),)
    sheet = cashback_sheet(block, block, (("08-01-2024", "COMPRA LOJA TESTE", 1, 1, 0.03),))
    outcome = dry_run(session, read(render((sheet,))), {}, None)
    assert outcome.scopes == 0
    assert outcome.labels == 0
