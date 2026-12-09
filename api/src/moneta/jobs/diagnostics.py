"""Lint job. A finding does not register a line."""

from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.observed import observed
from moneta.jobs.queue import enqueue, postpone
from moneta.models import Category, Job, Rule, RuleLint, RuleStat, Subcategory
from moneta.rules.document import ruleset_version
from moneta.rules.sources import compile_active
from moneta_classify.rule_facts import LintFacts, LintFinding, LintWindow
from moneta_classify.rule_lint import lint_rules

_LINT = "lint_rules"
_WAIT = timedelta(seconds=30)
_YEAR = 366
_TWO_YEARS = 731


def queue_lint(db: DbSession, when: datetime) -> None:
    """Wait 30 seconds after a ruleset change, and keep one queued lint."""
    payload: dict[str, object] = {"ruleset_version": ruleset_version(db)}
    waiting = _debounced(db)
    if waiting is None:
        enqueue(db, _LINT, payload, when + _WAIT)
        return
    waiting.payload = payload
    postpone(waiting, when + _WAIT)


def run_lint(db: DbSession, now: datetime) -> int:
    """Replace stored findings with a pass over the last 24 months.

    Returns:
        How many findings were stored.
    """
    as_of = now.date()
    window = LintWindow(as_of, as_of - timedelta(days=_YEAR), as_of - timedelta(days=_TWO_YEARS))
    facts = _facts(db, window)
    lines = observed(db, window.since_24)
    db.execute(delete(RuleLint))
    stored = 0
    version = ruleset_version(db)
    for item in lint_rules(compile_active(db), lines, facts):
        db.add(_row(item, now, version))
        stored += 1
    return stored


def _facts(db: DbSession, window: LintWindow) -> LintFacts:
    """Counts and inactive codes for the pure lint.

    Returns:
        The facts.
    """
    return LintFacts(window, _created(db), _counts(db, True), _counts(db, False), _inactive(db))


def _debounced(db: DbSession) -> Job | None:
    """The queued lint that a ruleset change owns.

    Returns:
        The job, or None. A nightly or manual run is left alone.
    """
    stmt = select(Job).where(Job.kind == _LINT, Job.status == "queued")
    for job in db.scalars(stmt):
        if "reason" not in job.payload:
            return job
    return None


def _created(db: DbSession) -> dict[str, date]:
    """Map a rule id to the day it was created.

    Returns:
        The dates.
    """
    found: dict[str, date] = {}
    for rule_id, created in db.execute(select(Rule.id, Rule.created_at)):
        found[str(rule_id)] = created.date()
    return found


def _counts(db: DbSession, hits: bool) -> dict[str, int]:
    """Map a rule id to its hit count or its override count.

    Returns:
        The counts.
    """
    found: dict[str, int] = {}
    stmt = select(RuleStat.rule_id, RuleStat.hits_total, RuleStat.overridden_total)
    for rule_id, total, changed in db.execute(stmt):
        found[str(rule_id)] = total if hits else changed
    return found


def _inactive(db: DbSession) -> frozenset[str]:
    """Codes a person has turned off.

    Returns:
        Category and subcategory codes.
    """
    codes: set[str] = set()
    for code in db.scalars(select(Category.code).where(Category.active.is_(False))):
        codes.add(code)
    for code in db.scalars(select(Subcategory.code).where(Subcategory.active.is_(False))):
        codes.add(code)
    return frozenset(codes)


def _row(item: LintFinding, now: datetime, version: int) -> RuleLint:
    """One stored finding.

    Returns:
        The row. It is not flushed yet.
    """
    return RuleLint(
        rule_id=UUID(item.rule_id),
        code=item.code,
        detail={"refs": list(item.detail)},
        computed_at=now,
        ruleset_version=version,
    )
