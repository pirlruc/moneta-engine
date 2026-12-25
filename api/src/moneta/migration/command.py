"""`migrate-legacy` prepares a reviewable map and can register legacy lines."""

import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.auth.service import find_user
from moneta.migration.apply import apply_book
from moneta.migration.counts import ApplyCounts
from moneta.migration.dry_run import Outcome, dry_run
from moneta.migration.tally import table_lines
from moneta_contracts.legacy import LegacyWorkbook
from moneta_ingest.errors import ParseError
from moneta_ingest.legacy_workbook import read


@dataclass(frozen=True)
class _Parsed:
    """The arguments of one run."""

    path: Path
    cutoff: date | None
    members: dict[str, str]
    apply: bool
    user: str | None
    children: tuple[str, ...] = ()
    show_names: bool = False


@dataclass(frozen=True)
class _Step:
    """How far one option advanced, and the value it carried."""

    steps: int
    cutoff: date | None = None
    apply: bool = False
    user: str | None = None
    child: str | None = None
    show_names: bool = False


@dataclass(frozen=True)
class _Actor:
    """The confirming user, or a refusal before the file is opened."""

    refused: bool
    code: int
    user_id: UUID | None = None


def migrate(argv: Sequence[str], db: DbSession, now: datetime) -> int:
    """Prepare mappings, or register legacy lines when `--apply` is set.

    A dry run writes scopes and unapplied mappings only. `--apply` also
    registers `legacy` lines for the named user and stages later rows. An
    unknown category, scope, or user returns 4 and writes nothing. The output
    holds counts, codes, and layout names. `--show-names` also prints the
    unknown names, and `--child` names a child category, once for each child.

    Returns:
        Zero when the run was stored, 2 for a bad command or a sheet that
        cannot be read, or 4 when a name is not in the taxonomy or the user is
        missing.
    """
    parsed = _args(argv)
    if parsed is None:
        return 2
    actor = _actor(db, parsed)
    if actor.refused:
        return actor.code
    try:
        book = read(parsed.path)
    except ParseError as error:
        print(" ".join(filter(None, (error.code, error.column))), file=sys.stderr)
        return 2
    except OSError:
        return 2
    outcome = dry_run(db, book, parsed.members, parsed.cutoff, parsed.children)
    if outcome.code is not None:
        db.rollback()
        _refuse(outcome, parsed.show_names)
        return 4
    _store(db, _Saved(book, parsed, outcome, actor.user_id, now))
    return 0


def _args(argv: Sequence[str]) -> _Parsed | None:
    """Parse the command tail.

    Returns:
        The parsed arguments, or None when they are not a valid run.
    """
    if not argv or argv[0].startswith("-"):
        return None
    parsed = _options(argv[1:])
    if parsed is None:
        return None
    return replace(parsed, path=Path(argv[0]))


def _options(argv: Sequence[str]) -> _Parsed | None:
    """Parse the flags after the path.

    Returns:
        The flags, or None when a flag is not valid. The path is empty.
    """
    members: dict[str, str] = {}
    steps: list[_Step] = []
    index = 0
    while index < len(argv):
        taken = _take(argv, index, members)
        if taken is None:
            return None
        steps.append(taken)
        index += taken.steps
    return _gathered(steps, members)


def _gathered(steps: Sequence[_Step], members: dict[str, str]) -> _Parsed:
    """Combine the flags. A repeated value flag keeps the last, except `--child`.

    Returns:
        The flags, with an empty path.
    """
    cutoff, user = _latest(steps)
    return _Parsed(
        Path(),
        cutoff,
        members,
        any(step.apply for step in steps),
        user,
        tuple(step.child for step in steps if step.child),
        any(step.show_names for step in steps),
    )


def _latest(steps: Sequence[_Step]) -> tuple[date | None, str | None]:
    """Return the last cutoff and the last user given.

    Returns:
        Both, each None when its flag was absent.
    """
    cutoffs = [step.cutoff for step in steps if step.cutoff]
    users = [step.user for step in steps if step.user]
    return next(reversed(cutoffs), None), next(reversed(users), None)


def _take(argv: Sequence[str], index: int, members: dict[str, str]) -> _Step | None:
    """Consume one flag.

    Returns:
        The step, or None when the flag is not valid.
    """
    flag = argv[index]
    if flag in {"--dry-run", "--apply"}:
        return _Step(1, apply=flag == "--apply")
    if flag == "--show-names":
        return _Step(1, show_names=True)
    if index + 1 >= len(argv):
        return None
    return _value(flag, argv[index + 1], members)


def _value(flag: str, value: str, members: dict[str, str]) -> _Step | None:
    """Read one flag that takes a value.

    Returns:
        The step, or None when the value is not valid.
    """
    if flag == "--cutoff":
        return _cutoff(value)
    if flag == "--member":
        return _Step(2) if _member(value, members) else None
    if flag in {"--user", "--child"}:
        return _named(flag, value)
    return None


def _named(flag: str, value: str) -> _Step | None:
    """Read a username or a child category.

    Returns:
        The step, or None when the name is blank.
    """
    if not value.strip():
        return None
    if flag == "--user":
        return _Step(2, user=value)
    return _Step(2, child=value)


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


def _actor(db: DbSession, parsed: _Parsed) -> _Actor:
    """Resolve the user an apply run confirms as.

    Returns:
        A dry run has no user. A missing flag or an unknown name is refused
        before the file is opened.
    """
    if not parsed.apply:
        return _Actor(False, 0)
    if parsed.user is None:
        return _Actor(True, 2)
    found = find_user(db, parsed.user)
    if found is None:
        print(f"unknown_user {parsed.user}", file=sys.stderr)
        return _Actor(True, 4)
    return _Actor(False, 0, found.id)


@dataclass(frozen=True)
class _Saved:
    """The book, the flags, and the confirming user for one commit."""

    book: LegacyWorkbook
    parsed: _Parsed
    outcome: Outcome
    user_id: UUID | None
    now: datetime


def _store(db: DbSession, saved: _Saved) -> None:
    """Commit a dry run, or register lines and then commit."""
    if saved.user_id is None:
        db.commit()
        _report(saved.outcome, saved.book)
        return
    counts = apply_book(db, saved.book, saved.parsed.cutoff, saved.user_id, saved.now)
    db.commit()
    _report(saved.outcome, saved.book)
    _applied(counts)


def _report(outcome: Outcome, book: LegacyWorkbook) -> None:
    """Print counts and row numbers. Cell text and amounts are not printed."""
    print(f"scopes {outcome.scopes}")
    print(f"labels {outcome.labels}")
    print(f"anomalies {outcome.anomalies}")
    print(f"held_back {outcome.held_back}")
    for line in table_lines(book):
        print(line)
    for item in book.anomalies:
        print(f"anomaly {item.table} {item.row}")


def _applied(counts: ApplyCounts) -> None:
    """Print how many lines were registered or staged. Cell text is not printed."""
    print(f"registered {counts.registered}")
    print(f"overlap {counts.overlap}")
    print(f"skipped {counts.skipped}")
    print(f"unlinked {counts.unlinked}")


def _refuse(outcome: Outcome, show_names: bool) -> None:
    """Print how many names blocked the run, and the names only when asked."""
    print(f"{outcome.code} {len(outcome.names)}", file=sys.stderr)
    if show_names:
        for name in outcome.names:
            print(f"{outcome.code} {name}", file=sys.stderr)
