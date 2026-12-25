"""A revert removes what only its lines supported, and lets go of the rest."""

from datetime import date
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from import_support import _household, _ledger_line, drop_lines
from moneta.migration.apply import matching_rows
from moneta.models import (
    CashbackEntry,
    CashbackProgram,
    LegacyOverlap,
    ReclassifyItem,
    ReclassifyRun,
    Rule,
    Statement,
    Txn,
    TxnLink,
)
from revert_support import confirmed, line, lines_of, reading, revert, upload
from staging_flow import _rewrite

_DAY = date(2024, 1, 2)


def test_a_rule_and_a_preview_let_go_of_the_line(account: tuple[TestClient, str]) -> None:
    """The rule stays without its origin, and the preview loses the item."""
    with _household(account) as (client, username, account_id):
        batch_id = upload(client, account_id)
        assert confirmed(client, batch_id) == 200
        made = lines_of(account_id)[0]
        rule_id = _rule_and_preview(made.id, made.confirmed_by)
        revert(client, batch_id)
        with reading() as db:
            rule = db.get(Rule, rule_id)
            assert rule is not None
            assert rule.created_from_txn_id is None
            assert not list(
                db.scalars(select(ReclassifyItem).where(ReclassifyItem.txn_id == made.id))
            )


def test_a_statement_settled_by_the_line_is_open_again(account: tuple[TestClient, str]) -> None:
    """A statement of another file loses its payment and its reconciliation."""
    with _household(account) as (client, _, account_id):
        batch_id = upload(client, account_id)
        assert confirmed(client, batch_id) == 200
        made = lines_of(account_id)[0]
        with reading() as db:
            paid = _statement(account_id, None, made.id)
            db.add(paid)
            db.flush()
            paid_id = paid.id
        try:
            revert(client, batch_id)
            with reading() as db:
                found = db.get(Statement, paid_id)
                assert found is not None
                assert (found.settlement_txn_id, found.reconciled) == (None, False)
        finally:
            with reading() as db:
                db.execute(delete(Statement).where(Statement.id == paid_id))


def test_the_statement_and_cashback_of_the_file_go(account: tuple[TestClient, str]) -> None:
    """A line of another file that belonged to the statement stays, without it."""
    with _household(account) as (client, username, account_id):
        batch_id = upload(client, account_id)
        assert confirmed(client, batch_id) == 200
        _ledger_line(account_id, username)
        program_id = _statement_with_cashback(account_id, batch_id)
        try:
            revert(client, batch_id)
            kept = lines_of(account_id)
            assert [item.statement_id for item in kept] == [None]
            with reading() as db:
                entries = select(CashbackEntry).where(CashbackEntry.program_id == program_id)
                assert not list(db.scalars(entries))
                assert not list(
                    db.scalars(select(Statement).where(Statement.account_id == account_id))
                )
        finally:
            with reading() as db:
                db.execute(delete(CashbackProgram).where(CashbackProgram.id == program_id))


def test_a_child_of_another_file_is_unlinked_and_counted(account: tuple[TestClient, str]) -> None:
    """The link goes, the child keeps its labels."""
    with _household(account) as (client, username, account_id):
        batch_id = upload(client, account_id)
        assert confirmed(client, batch_id) == 200
        parent = lines_of(account_id)[0]
        _ledger_line(account_id, username)
        with reading() as db:
            child = db.scalars(
                select(Txn.id).where(Txn.account_id == account_id, Txn.batch_id.is_(None))
            ).one()
            link = TxnLink(
                from_txn_id=child, to_txn_id=parent.id, link_type="refund", created_by="manual"
            )
            db.add(link)
        assert revert(client, batch_id)["unlinked_count"] == 1
        assert [item.id for item in lines_of(account_id)] == [child]
        with reading() as db:
            drop_lines(db, [child])


def test_a_claimed_overlap_row_returns(account: tuple[TestClient, str]) -> None:
    """Confirming holds the carried row. The revert frees it."""
    with _household(account) as (client, _, account_id):
        held_id = _overlap()
        try:
            batch_id = upload(client, account_id)
            _rewrite(str(line(client, batch_id)["id"]), "proposal", "source", "legacy")
            assert confirmed(client, batch_id) == 200
            assert not _matches()
            revert(client, batch_id)
            assert _matches()
        finally:
            with reading() as db:
                db.execute(delete(LegacyOverlap).where(LegacyOverlap.id == held_id))


def _overlap() -> UUID:
    """Hold one workbook row that matches the synthetic line.

    Returns:
        Its id.
    """
    with reading() as db:
        held = LegacyOverlap(
            value_date=_DAY,
            description_norm="COMPRA LOJA TESTE",
            amount_minor=-1050,
            legacy_category="Casa",
            scope_label="Conjunta",
            row_no=900_001,
            source="conta",
        )
        db.add(held)
        db.flush()
        return held.id


def _matches() -> bool:
    """Return whether a new export could claim the held row."""
    with reading() as db:
        return matching_rows(db, _DAY, "COMPRA LOJA TESTE", -1050) is not None


def _rule_and_preview(txn_id: UUID, user_id: UUID) -> UUID:
    """Make a rule from a line, and a preview that lists the line.

    Returns:
        The rule id.
    """
    with reading() as db:
        rule = Rule(
            name=f"origem {uuid4().hex[:8]}",
            match={},
            action={},
            origin="from_transaction",
            created_from_txn_id=txn_id,
            created_by=user_id,
            updated_by=user_id,
            priority=1_000_000 + uuid4().int % 1_000_000,
        )
        db.add(rule)
        run = ReclassifyRun(
            kind="ruleset",
            ruleset_version=1,
            filter={},
            status="previewed",
            counts={},
            result_hash=b"\x00" * 32,
            created_by=user_id,
        )
        db.add(run)
        db.flush()
        db.add(ReclassifyItem(run_id=run.id, txn_id=txn_id, before={}, after={}))
        return rule.id


def _statement(account_id: str, batch_id: str | None, settled_by: UUID | None) -> Statement:
    """Build a card statement.

    Returns:
        The unsaved statement.
    """
    return Statement(
        account_id=UUID(account_id),
        batch_id=None if batch_id is None else UUID(batch_id),
        period_start=_DAY,
        period_end=_DAY,
        statement_date=_DAY,
        previous_balance_minor=0,
        purchases_minor=1050,
        payments_minor=0,
        new_balance_minor=1050,
        amount_debited_minor=1050,
        settlement_txn_id=settled_by,
        reconciled=settled_by is not None,
    )


def _statement_with_cashback(account_id: str, batch_id: str) -> UUID:
    """Give the file a statement with cashback, and put a line of no file on it.

    Returns:
        The cashback programme id.
    """
    with reading() as db:
        program = CashbackProgram(code=f"p{uuid4().hex[:8]}", name="Programa teste")
        statement = _statement(account_id, batch_id, None)
        db.add_all([program, statement])
        db.flush()
        for item in db.scalars(select(Txn).where(Txn.account_id == account_id)):
            item.statement_id = statement.id
            db.add(
                CashbackEntry(
                    program_id=program.id,
                    txn_id=item.id if item.batch_id else None,
                    statement_id=statement.id,
                    entry_date=_DAY,
                    merchant="LOJA TESTE",
                    base_minor=1050,
                    cashback_minor=10,
                    source="statement",
                )
            )
        return program.id
