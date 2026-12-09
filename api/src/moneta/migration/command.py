"""`migrate-legacy` prepares a reviewable map. It does not register a line."""

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session as DbSession

from moneta.migration.dry_run import Outcome, dry_run
from moneta_contracts.legacy import LegacyAnomaly
from moneta_ingest.errors import ParseError
from moneta_ingest.legacy_workbook import read


@dataclass(frozen=True)
class _Parsed:
    """The arguments of one dry run."""

    path: Path
    cutoff: date | None
    members: dict[str, str]


@dataclass(frozen=True)
class _Step:
    """How far one option advanced, and a cutoff when the option was one."""

    steps: int
    cutoff: date | None = None


def migrate(argv: Sequence[str], db: DbSession) -> int:
    """Prepare mappings for a workbook, or refuse `--apply`.

    `--apply` returns 3 and does not read the file. A workbook that names an
    unknown category or scope returns 4 and writes nothing. A dry run writes
    scopes and unapplied mappings only.

    Returns:
        Zero when the map was written, 2 for a bad command, 3 when apply was
        asked for, or 4 when a name is not in the taxonomy.
    """
    if "--apply" in argv:
        return 3
    parsed = _args(argv)
    if parsed is None:
        return 2
    try:
        book = read(parsed.path)
    except (ParseError, OSError):
        return 2
    outcome = dry_run(db, book, parsed.members, parsed.cutoff)
    if outcome.code is not None:
        db.rollback()
        _refuse(outcome)
        return 4
    db.commit()
    _report(outcome, book.anomalies)
    return 0


def _args(argv: Sequence[str]) -> _Parsed | None:
    """Parse the command tail.

    Returns:
        The parsed arguments, or None when they are not a dry run.
    """
    if not argv or argv[0].startswith("-"):
        return None
    parsed = _options(argv[1:])
    if parsed is None:
        return None
    cutoff, members = parsed
    return _Parsed(Path(argv[0]), cutoff, members)


def _options(argv: Sequence[str]) -> tuple[date | None, dict[str, str]] | None:
    """Parse the flags after the path.

    Returns:
        The cutoff and member names, or None when a flag is not valid.
    """
    cutoff: date | None = None
    members: dict[str, str] = {}
    index = 0
    while index < len(argv):
        taken = _take(argv, index, members)
        if taken is None:
            return None
        if taken.cutoff is not None:
            cutoff = taken.cutoff
        index += taken.steps
    return cutoff, members


def _take(argv: Sequence[str], index: int, members: dict[str, str]) -> _Step | None:
    """Consume one flag.

    Returns:
        The step, or None when the flag is not valid.
    """
    flag = argv[index]
    if flag == "--dry-run":
        return _Step(1)
    if index + 1 >= len(argv):
        return None
    value = argv[index + 1]
    if flag == "--cutoff":
        return _cutoff(value)
    if flag == "--member":
        return _Step(2) if _member(value, members) else None
    return None


def _cutoff(value: str) -> _Step | None:
    """Read a cutoff day.

    Returns:
        The step, or None when the day is not `YYYY-MM-DD`.
    """
    try:
        return _Step(2, date.fromisoformat(value))
    except ValueError:
        return None


def _member(value: str, members: dict[str, str]) -> bool:
    """Store one `label=name` pair.

    Returns:
        Whether the pair had both sides.
    """
    label, sep, name = value.partition("=")
    if sep != "=" or not label.strip() or not name.strip():
        return False
    members[label] = name.strip()
    return True


def _report(outcome: Outcome, anomalies: Sequence[LegacyAnomaly]) -> None:
    """Print counts and anomaly locations. Cell text is not printed."""
    print(f"scopes {outcome.scopes}")
    print(f"labels {outcome.labels}")
    print(f"anomalies {outcome.anomalies}")
    print(f"held_back {outcome.held_back}")
    for item in anomalies:
        print(f"anomaly {item.table} {item.row}")


def _refuse(outcome: Outcome) -> None:
    """Print the names that blocked the run."""
    for name in outcome.names:
        print(f"{outcome.code} {name}", file=sys.stderr)
