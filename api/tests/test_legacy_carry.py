"""A confirmed import takes the staged overlap rows that sum to it."""

from dataclasses import dataclass
from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from auth_support import csrf, database
from import_support import _CSV, _household, _object
from ledger_support import call
from moneta.migration.carry import carried_many
from moneta.models import (
    Allocation,
    Category,
    HouseholdMember,
    LegacyLabelMap,
    LegacyOverlap,
    Scope,
    Subcategory,
    Tag,
)
from moneta_ingest.normalize import description_norm
from staging_flow import _pending, _stage
from staging_support import allocations_of

pytest_plugins = ("legacy_support",)

_DAY = date(2024, 1, 2)
_NORMS = (
    "LINHA JUNTA",
    "LINHA NENHUMA",
    "LINHA OUTRA",
    "LINHA SOZINHA",
    "LINHA MAPA",
    "LINHA LIMPA",
)
_SCOPE = "Isolada - Carry"
_LABEL = "Detalhe carry"


def carried_parts(
    session: Session, day: date, norm: str, amount: int
) -> list[dict[str, object]] | None:
    """Ask for the carried labels of one line."""
    return carried_many(session, [(day, norm, amount)])[0]


def test_a_joint_line_keeps_each_staged_part(session: Session) -> None:
    """Two staged amounts become two allocations when they sum to the line."""
    _clear(session)
    session.add(_row(_Held("LINHA JUNTA", -40, "Despesas Casa", "Conjunta", None, 1)))
    session.add(_row(_Held("LINHA JUNTA", -60, "Despesas Casa", "Conjunta", None, 2)))
    session.flush()
    parts = carried_parts(session, _DAY, "LINHA JUNTA", -100)
    assert parts is not None
    assert [part["amount_minor"] for part in parts] == [-40, -60]
    assert parts[0]["category_code"] == "casa"
    assert parts[0]["subcategory_code"] is None
    assert carried_parts(session, _DAY, "LINHA NENHUMA", -100) is None
    _clear(session)


def test_a_personal_detail_keeps_its_subcategory_and_tag(session: Session) -> None:
    """A mapped detail names the subcategory and the tag that still exists."""
    _clear(session)
    _personal(session)
    session.add(_row(_Held("LINHA MAPA", -100, "Despesas Casa", _SCOPE, _LABEL, 1)))
    session.flush()
    parts = carried_parts(session, _DAY, "LINHA MAPA", -100)
    assert parts is not None
    assert parts[0]["scope_code"] == "pcarry"
    assert parts[0]["subcategory_code"] == "carry_detail"
    tags = parts[0]["tags"]
    assert tags == ["carry_tag"]
    _clear(session)


def test_an_unknown_label_carries_nothing(session: Session) -> None:
    """A missing scope, category, or map does not replace the proposal."""
    _clear(session)
    session.add(_row(_Held("LINHA OUTRA", -10, "Despesas Casa", "Outra", None, 1)))
    session.add(_row(_Held("LINHA SOZINHA", -10, "Despesas Casa", "Isolada - Missing", None, 1)))
    session.add(_row(_Held("LINHA LIMPA", -10, "Nope", "Conjunta", "Sem mapa", 1)))
    session.add(_row(_Held("LINHA LIMPA", -20, "Despesas Casa", "Conjunta", "Sem mapa", 2)))
    cleared = _row(_Held("LINHA LIMPA", -30, "Despesas Casa", "Conjunta", "Mapa vazio", 3))
    session.add(cleared)
    session.flush()
    session.add(
        LegacyLabelMap(
            legacy_category="Despesas Casa",
            legacy_label="Mapa vazio",
            subcategory_id=None,
            tag_ids=[],
        )
    )
    session.flush()
    assert carried_parts(session, _DAY, "LINHA OUTRA", -10) is None
    assert carried_parts(session, _DAY, "LINHA SOZINHA", -10) is None
    assert carried_parts(session, _DAY, "LINHA LIMPA", -10) is None
    missing = carried_parts(session, _DAY, "LINHA LIMPA", -20)
    cleared_map = carried_parts(session, _DAY, "LINHA LIMPA", -30)
    assert missing is not None
    assert missing[0]["subcategory_code"] is None
    assert cleared_map is not None
    assert cleared_map[0]["subcategory_code"] is None
    _clear(session)


def test_confirming_a_match_claims_the_staged_rows(
    account: tuple[TestClient, str],
) -> None:
    """The inbox shows the staged split, and confirming it claims those rows."""
    norm = description_norm("COMPRA LOJA TESTE")
    _seed(norm)
    with _household(account) as (client, _name, account_id):
        batch = _stage(client, account_id, _CSV.encode())
        status, text = call(client, "POST", f"/api/v1/imports/{batch}:reclassify")
        assert status == 200, text
        row = _pending(client, batch)
        stored = row.get("proposal")
        assert isinstance(stored, dict)
        assert stored.get("source") == "legacy"
        sent = client.post(
            f"/api/v1/staging/rows/{row['id']}:confirm",
            json={"allocations": allocations_of(row), "proposal_hash": row["proposal_hash"]},
            headers=csrf(client),
        )
        assert sent.status_code == 200, sent.text
        body = _object(sent.text)
        txn_ids = body.get("txn_ids")
        assert isinstance(txn_ids, list)
        assert _left(norm) == 0
        assert _legacy_parts(str(txn_ids[0])) == 2
    _drop(norm)


def _personal(db: Session) -> None:
    """Insert one personal scope and a mapped detail."""
    member = HouseholdMember(display_name="Membro Fixturea", kind="adult", is_settlement_party=True)
    db.add(member)
    db.flush()
    db.add(
        Scope(
            code="pcarry",
            label={"pt-PT": "Pessoal", "en": "Personal"},
            kind="personal",
            member_id=member.id,
            legacy_label=_SCOPE,
        )
    )
    category = db.scalars(select(Category).where(Category.code == "casa")).one()
    sub = Subcategory(
        category_id=category.id,
        code="carry_detail",
        label={"pt-PT": "Detalhe", "en": "Detail"},
    )
    tag = Tag(name="carry_tag", kind="other")
    db.add(sub)
    db.add(tag)
    db.flush()
    db.add(
        LegacyLabelMap(
            legacy_category="Despesas Casa",
            legacy_label=_LABEL,
            subcategory_id=sub.id,
            tag_ids=[tag.id, uuid4()],
        )
    )


@dataclass(frozen=True)
class _Held:
    """One staged amount used by a test."""

    norm: str
    amount: int
    category: str
    scope: str
    label: str | None
    row_no: int


def _row(held: _Held) -> LegacyOverlap:
    """Build one staged row.

    Returns:
        The row.
    """
    return LegacyOverlap(
        value_date=_DAY,
        description_norm=held.norm,
        amount_minor=held.amount,
        legacy_category=held.category,
        legacy_label=held.label,
        scope_label=held.scope,
        row_no=held.row_no,
        source="conta",
    )


def _seed(norm: str) -> None:
    """Stage two amounts that sum to the synthetic checking line."""
    with database() as db:
        _drop_norm(db, norm)
        db.add(_row(_Held(norm, -500, "Despesas Casa", "Conjunta", None, 1)))
        db.add(_row(_Held(norm, -550, "Despesas Casa", "Conjunta", None, 2)))


def _left(norm: str) -> int:
    """Return how many staged rows of this description are still free to claim.

    Returns:
        The count.
    """
    with database() as db:
        found = db.scalar(
            select(func.count())
            .select_from(LegacyOverlap)
            .where(
                LegacyOverlap.description_norm == norm,
                LegacyOverlap.claimed_txn_id.is_(None),
            )
        )
    return 0 if found is None else int(found)


def _legacy_parts(txn_id: str) -> int:
    """Return how many legacy allocations the line has.

    Returns:
        The count.
    """
    with database() as db:
        found = db.scalar(
            select(func.count())
            .select_from(Allocation)
            .where(Allocation.txn_id == txn_id, Allocation.source == "legacy")
        )
    return 0 if found is None else int(found)


def _clear(db: Session) -> None:
    """Remove the rows this module inserts."""
    db.execute(delete(LegacyOverlap).where(LegacyOverlap.description_norm.in_(_NORMS)))
    labels = (_LABEL, "Mapa vazio")
    db.execute(delete(LegacyLabelMap).where(LegacyLabelMap.legacy_label.in_(labels)))
    db.execute(delete(Subcategory).where(Subcategory.code == "carry_detail"))
    db.execute(delete(Tag).where(Tag.name == "carry_tag"))
    member_ids = list(db.scalars(select(Scope.member_id).where(Scope.code == "pcarry")))
    db.execute(delete(Scope).where(Scope.code == "pcarry"))
    db.execute(delete(HouseholdMember).where(HouseholdMember.id.in_(member_ids)))
    db.flush()


def _drop(norm: str) -> None:
    """Remove staged rows left by the inbox test."""
    with database() as db:
        _drop_norm(db, norm)


def _drop_norm(db: Session, norm: str) -> None:
    """Delete staged rows of one description."""
    db.execute(delete(LegacyOverlap).where(LegacyOverlap.description_norm == norm))
