"""Synthetic workbooks and cleanup for the legacy dry run."""

from collections.abc import Iterator

import pytest
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from auth_support import database
from moneta.models import (
    Allocation,
    AppUser,
    CashbackEntry,
    Category,
    HouseholdMember,
    ImportRow,
    Job,
    LegacyLabelMap,
    LegacyOverlap,
    ReferenceIncome,
    Scope,
    ScopeShare,
    SettlementAdjustment,
    Subcategory,
    Tag,
    Txn,
    TxnLink,
)
from moneta_ingest.synthetic_legacy import (
    bank_sheet,
    card_sheet,
    cash_sheet,
    render,
    scope_sheet,
)

PERSONAL = ("Isolada - Fixturea", "Isolada - Fixtureb", "Isolada - A")
CHILDREN = ("Despesas Fixturec", "Despesas Fixtured")
MARKS = (
    "TIPO TESTE",
    "GRUPO TESTE - TIPO TESTE",
    "RARO TESTE",
    "UNICO TESTE",
    "Loja",
)
TAGS = ("GRUPO TESTE", "RARO TESTE", "UNICO TESTE", "Loja")
CODES = ("tipo_teste", "outros")


def line(
    detail: str | None,
    scope: str = "Conjunta",
    category: str = "Despesas Casa",
) -> tuple[object, ...]:
    """Return one synthetic bank row.

    Returns:
        The cells.
    """
    return ("02-01-2024", "03-01-2024", "COMPRA LOJA TESTE", -1.5, scope, category, detail)


def conta_book(rows: tuple[tuple[object, ...], ...]) -> bytes:
    """Return a workbook with one bank table.

    Returns:
        The xlsx bytes.
    """
    return render((bank_sheet(rows),))


def dated_book(rows: tuple[tuple[object, ...], ...]) -> bytes:
    """Return a bank table plus a scope sheet dated 2024-06-01.

    Returns:
        The xlsx bytes.
    """
    ajuda = (
        ("Conjunta", "01-06-2024"),
        ("Isolada - Fixturea", None),
        ("Isolada - Fixtureb", None),
    )
    return render((bank_sheet(rows), scope_sheet(ajuda)))


def movement_book(
    rows: tuple[tuple[object, ...], ...],
    cash: tuple[tuple[object, ...], ...],
    card: tuple[tuple[object, ...], ...],
) -> bytes:
    """Return bank, cash, and card tables.

    Returns:
        The xlsx bytes.
    """
    return render((bank_sheet(rows), cash_sheet(cash), card_sheet(card)))


def curated_rows() -> tuple[tuple[object, ...], ...]:
    """Return the rows that exercise frequent, trip, and rare details.

    Returns:
        The cells.
    """
    frequent = tuple(line("TIPO TESTE") for _step in range(5))
    places = tuple(line("GRUPO TESTE - TIPO TESTE") for _step in range(3))
    return (
        *frequent,
        *places,
        line("RARO TESTE"),
        line("UNICO TESTE"),
        line(None, "Isolada - Fixturea"),
        line(None, "Isolada - Fixtureb"),
    )


_TEXTS = ("COMPRA LOJA TESTE", "COMPRA LOJA CASA", "COMPRA LOJA OUTRA", "TAXA TESTE")


_INCOMES = ("Rendimento teste", "Ordenado Mensal Conjunto")


def forget(db: Session) -> None:
    """Remove the synthetic scopes, mappings, tags, and legacy lines this slice writes."""
    owned = select(AppUser.id).where(AppUser.username == "legacyapply")
    txn_ids = select(Txn.id).where(Txn.confirmed_by.in_(owned))
    db.execute(delete(Job).where(Job.payload == {"source": "legacy"}))
    db.execute(
        delete(TxnLink).where(or_(TxnLink.from_txn_id.in_(txn_ids), TxnLink.to_txn_id.in_(txn_ids)))
    )
    db.execute(delete(CashbackEntry).where(CashbackEntry.txn_id.in_(txn_ids)))
    db.execute(delete(CashbackEntry).where(CashbackEntry.merchant.in_(_TEXTS)))
    db.execute(delete(Txn).where(Txn.confirmed_by.in_(owned)))
    db.execute(delete(LegacyOverlap).where(LegacyOverlap.description_norm.in_(_TEXTS)))
    db.execute(delete(SettlementAdjustment).where(SettlementAdjustment.label == "Ajuste teste"))
    db.execute(delete(ReferenceIncome).where(ReferenceIncome.label.in_(_INCOMES)))
    db.execute(delete(AppUser).where(AppUser.username == "legacyapply"))
    members = select(Scope.member_id).where(Scope.legacy_label.in_(PERSONAL))
    db.execute(delete(ScopeShare).where(ScopeShare.member_id.in_(members)))
    ids = list(db.scalars(members))
    db.execute(delete(LegacyLabelMap).where(LegacyLabelMap.legacy_label.in_(MARKS)))
    db.execute(delete(Scope).where(Scope.legacy_label.in_(PERSONAL)))
    db.execute(delete(HouseholdMember).where(HouseholdMember.id.in_(ids)))
    casa = db.scalars(select(Category).where(Category.code == "casa")).one()
    db.execute(
        delete(Subcategory).where(
            Subcategory.category_id == casa.id,
            Subcategory.code.in_(CODES),
        )
    )
    db.execute(delete(Tag).where(Tag.name.in_(TAGS)))
    for child in db.scalars(select(Category).where(Category.legacy_name.in_(CHILDREN))):
        child.legacy_name = None
    joint = db.scalars(select(Scope).where(Scope.code == "joint")).one()
    if joint.legacy_label == "Conjunta":
        joint.legacy_label = None


@pytest.fixture
def session() -> Iterator[Session]:
    """Open a test session and remove the synthetic rows afterwards."""
    with database() as db:
        yield db
        forget(db)


def names() -> dict[str, str]:
    """Return one explicit display name.

    Returns:
        The member flag.
    """
    return {"Isolada - Fixturea": "Membro Fixturea"}


def mapping(db: Session, label: str) -> LegacyLabelMap:
    """Return one stored mapping.

    Returns:
        The row.
    """
    return db.scalars(select(LegacyLabelMap).where(LegacyLabelMap.legacy_label == label)).one()


def subcategory_of(db: Session, row: LegacyLabelMap) -> Subcategory:
    """Return the subcategory a mapping points at.

    Returns:
        The subcategory.
    """
    return db.scalars(select(Subcategory).where(Subcategory.id == row.subcategory_id)).one()


def tag_of(db: Session, row: LegacyLabelMap) -> Tag:
    """Return the first tag on a mapping.

    Returns:
        The tag.
    """
    return db.scalars(select(Tag).where(Tag.id == row.tag_ids[0])).one()


def member(db: Session, name: str) -> HouseholdMember:
    """Return a member by display name.

    Returns:
        The member.
    """
    return db.scalars(select(HouseholdMember).where(HouseholdMember.display_name == name)).one()


def share_count(db: Session) -> int:
    """Count share rows.

    Returns:
        The count.
    """
    return len(list(db.scalars(select(ScopeShare.member_id))))


def rare_maps(db: Session) -> int:
    """Count mappings for the rare synthetic label.

    Returns:
        The count.
    """
    rows = db.scalars(select(LegacyLabelMap.id).where(LegacyLabelMap.legacy_label == "RARO TESTE"))
    return len(list(rows))


def ledger_ids(db: Session) -> tuple[tuple[object, ...], ...]:
    """Return the ledger ids a dry run must leave untouched.

    Returns:
        One id tuple per table.
    """
    return (
        tuple(db.scalars(select(Txn.id))),
        tuple(db.scalars(select(Allocation.id))),
        tuple(db.scalars(select(CashbackEntry.id))),
        tuple(db.scalars(select(SettlementAdjustment.id))),
        tuple(db.scalars(select(ImportRow.id))),
        tuple(db.scalars(select(ReferenceIncome.id))),
        tuple(db.scalars(select(LegacyOverlap.id))),
    )
