"""Fit the in-memory model from confirmed lines and store its metrics."""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.memory import loaded, refuse, refused, remember
from moneta.jobs.refresh import open_batches, queue_batches
from moneta.models import Allocation, Category, ModelRun, Scope, Subcategory, Txn
from moneta_classify.evaluate import evaluate_samples, metrics_document
from moneta_classify.features import Sample, SampleLabel, SampleText
from moneta_classify.model import train_model

_CODE = "1"
_NEWEST = 50_000
_Row = tuple[Txn, Allocation, str, str, str | None]


@dataclass(frozen=True)
class _Stored:
    """The fields of one model run."""

    version: str
    count: int
    metrics: dict[str, str]
    thresholds: dict[str, str]
    active: bool


def retrain(db: DbSession, now: datetime) -> None:
    """Train from the ledger. A ledger that cannot be split stores no active model.

    When another version becomes active, every open batch is queued again.

    The session is committed after the read, so no transaction is open while the model is fitted.
    A version that this process already holds, or already failed to fit, is not fitted again.
    """
    rows = _rows(db)
    if not rows:
        return
    samples = [_sample(txn, part, scope, category, sub) for txn, part, scope, category, sub in rows]
    version = _version(rows)
    if _settled(db, now, version):
        return
    db.commit()
    try:
        metrics = evaluate_samples(samples, (), samples[0].label.scope_code)
        fitted = train_model(samples)
    except ValueError:
        refuse(version)
        skipped = _Stored(version, len(samples), {"skipped": "time_split"}, {}, False)
        _save(db, now, skipped)
        return
    remember(version, fitted)
    _announce(db, now, version)
    document = metrics_document(metrics)
    ready = _Stored(
        version,
        len(samples),
        document,
        {"high_confidence_threshold": document["threshold"]},
        True,
    )
    _save(db, now, ready)


def _rows(db: DbSession) -> list[_Row]:
    """Confirmed allocations of the newest 50,000 lines. Staged rows are not in this table.

    Returns:
        The training rows.
    """
    newest = select(Txn.id).order_by(Txn.value_date.desc(), Txn.id.desc()).limit(_NEWEST)
    stmt = (
        select(Txn, Allocation, Scope.code, Category.code, Subcategory.code)
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Scope, Scope.id == Allocation.scope_id)
        .join(Category, Category.id == Allocation.category_id)
        .outerjoin(Subcategory, Subcategory.id == Allocation.subcategory_id)
        .where(Txn.id.in_(newest))
    )
    found: list[_Row] = []
    for txn, part, scope, category, sub in db.execute(stmt):
        found.append((txn, part, scope, category, sub))
    return found


def _sample(txn: Txn, part: Allocation, scope: str, category: str, sub: str | None) -> Sample:
    """One allocation the model may learn from.

    Returns:
        The sample.
    """
    sign = "debit" if txn.amount_minor < 0 else "credit"
    return Sample(
        text=SampleText(
            txn.description_norm, txn.merchant_key, txn.txn_type, str(txn.account_id), sign
        ),
        label=SampleLabel(scope, category, sub),
        amount_minor=part.amount_minor,
        value_date=txn.value_date,
        weight=_weight(part.amount_minor, txn.amount_minor),
    )


def _weight(part: int, total: int) -> Decimal:
    """The part's share of its line.

    Returns:
        A share in 0..1, or 1 when the line amount is zero.
    """
    if total == 0:
        return Decimal(1)
    return (Decimal(abs(part)) / Decimal(abs(total))).quantize(Decimal("0.0001"))


def _version(rows: list[_Row]) -> str:
    """Hash what the model learns from each part, and the code version.

    Returns:
        The version string. A label or an amount that changes in place changes it.
    """
    parts = sorted(
        f"{part.id}:{scope}:{category}:{sub or ''}:{part.amount_minor}"
        for _txn, part, scope, category, sub in rows
    )
    body = ",".join(parts) + f"|{_CODE}"
    return hashlib.sha256(body.encode()).hexdigest()


def _settled(db: DbSession, now: datetime, version: str) -> bool:
    """Make a held version active again, or leave a failed one alone.

    Returns:
        False when the version has to be fitted: it is new, or its run was rolled back.
    """
    if not loaded(version) and not refused(version):
        return False
    found = db.scalars(select(ModelRun).where(ModelRun.version == version)).first()
    if found is None:
        return False
    if loaded(version):
        _announce(db, now, version)
        _activate(db, found)
    return True


def _announce(db: DbSession, now: datetime, version: str) -> None:
    """Queue the open batches when this version is about to replace another as active.

    It runs before the run is written: jobs come before model runs in the lock order.
    """
    stmt = select(ModelRun.version).where(ModelRun.active.is_(True))
    if db.scalars(stmt).first() != version:
        queue_batches(db, open_batches(db), now)


def _save(db: DbSession, now: datetime, stored: _Stored) -> None:
    """Insert the run, or keep the one that already has this version."""
    found = db.scalars(select(ModelRun).where(ModelRun.version == stored.version)).first()
    if found is not None:
        if stored.active:
            _activate(db, found)
        return
    if stored.active:
        _clear(db)
    db.add(
        ModelRun(
            version=stored.version,
            trained_at=now,
            n_samples=stored.count,
            metrics=stored.metrics,
            thresholds=stored.thresholds,
            active=stored.active,
        )
    )


def _activate(db: DbSession, chosen: ModelRun) -> None:
    """Make one existing run the active one."""
    _clear(db)
    chosen.active = True


def _clear(db: DbSession) -> None:
    """Clear the active flag. At most one run stays active."""
    stmt = select(ModelRun).where(ModelRun.active.is_(True))
    for row in db.scalars(stmt):
        row.active = False
    # One flush writes rows in id order, and the unique index refuses a second active row.
    db.flush()
