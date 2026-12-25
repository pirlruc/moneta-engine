"""Merchant aliases and the ruleset version reach an import."""

from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from import_support import _household
from json_support import nested
from ledger_support import call
from moneta.jobs.merchants import recompute
from moneta.models import ImportRow, Job, Setting
from moneta.rules import sources
from moneta_classify.rule_eval import SourceRule
from pipeline_support import (
    Line,
    merchant,
    post,
    session,
    staged,
)
from worker_support import wipe_jobs

_START = date(2024, 3, 1)
_WHEN = datetime(2031, 1, 1, tzinfo=UTC)


def test_an_alias_names_the_merchant(account: tuple[TestClient, str]) -> None:
    """Aliases: the import uses them, and a later change reaches pending rows."""
    shop, known, renamed = merchant(), merchant(), merchant()
    with _household(account) as (client, _name, account_id):
        alias: dict[str, object] = {"pattern": f"{shop}*", "canonical": known}
        saved = post(client, "/api/v1/merchant-aliases", alias)
        try:
            (row,) = staged(client, account_id, [Line(_START, f"COMPRA {shop}", -100)])
            assert nested(row["parsed"])["merchant_key"] == _key(known)
            later: dict[str, object] = {"pattern": f"{shop}*", "canonical": renamed, "priority": 5}
            second = post(client, "/api/v1/merchant-aliases", later)
            wipe_jobs()
            with session() as db:
                recompute(db, _WHEN)
                queued = select(Job.run_after).where(Job.kind == "reclassify_staging")
                assert _WHEN in db.scalars(queued).all()
                db.commit()
                wipe_jobs()
                found = db.get_one(ImportRow, UUID(str(row["id"])))
                assert found.parsed["merchant_key"] == _key(renamed)
            call(client, "DELETE", f"/api/v1/merchant-aliases/{second['id']}")
        finally:
            call(client, "DELETE", f"/api/v1/merchant-aliases/{saved['id']}")


def test_older_rules_are_not_stamped_as_newer(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ruleset version is read before the rules are."""
    load = sources._sources
    seen: list[int] = []

    def bumped(db: DbSession) -> list[SourceRule]:
        found = load(db)
        with session() as other:
            row = other.get_one(Setting, "ruleset_version")
            seen.append(int(str(row.value)))
            row.value = seen[-1] + 1
            other.commit()
        return found

    with _household(account) as (client, _name, account_id):
        monkeypatch.setattr(sources, "_sources", bumped)
        (row,) = staged(client, account_id, [Line(_START, f"COMPRA {merchant()}", -100)])
        with session() as db:
            found = db.get_one(ImportRow, UUID(str(row["id"])))
            assert found.proposal_ruleset_version == seen[0]


def _key(name: str) -> str:
    """Return the merchant key of a name."""
    return " ".join(name.split()[:3])
