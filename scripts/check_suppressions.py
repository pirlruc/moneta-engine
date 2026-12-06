#!/usr/bin/env python3
# Vendored from pirlruc/commondevops@v6.14.0 (85642000933044afaec717d6b58a741dfe62b226).
"""Fail a diff that adds a suppression or lowers a numeric gate.

A suppression marker on an added line is allowed only when that line cites
``deviation: <ID>`` and ``docs/guardrail-deviations.yml`` has that entry with
``epic``, ``approved_by``, and a ``review`` date that is not past and not
further out than ``lint_exception_max_days``.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from pathlib import Path


def _re(*parts: str) -> re.Pattern[str]:
    return re.compile("".join(parts))


_DEVIATION_CITE = _re(r"deviation:\s*([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d{3})")
_ENTRY_ID = re.compile(r"^\s*- id:\s*(\S+)\s*$")
_ENTRY_FIELD = re.compile(r"^\s+(epic|approved_by|review|key):\s*(.+?)\s*$")
_THRESHOLD = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(-?\d+(?:\.\d+)?)\s*(?:#.*)?$")
_SMALLER_IS_WEAKER = re.compile(r"(coverage|_min|score_min)$")
_LARGER_IS_WEAKER = re.compile(
    r"(^max_|_max$|_max_|max_errors|max_days|timeout|limit_lines)"
)
_SLEEP = _re(
    r"\b(?:time\.",
    "sleep",
    r"|Thread\.",
    "sleep",
    r"|this_thread::",
    "sleep",
    r"_for|",
    "sleep",
    r")\s*\(",
)
_EMPTY_CATCH = _re(r"catch\s*(\([^)]*\))?\s*\{\s*\}")
_EXCEPT_PASS = _re(r"except\b[^:\n]*:\s*", "pass", r"\b")
_EXCEPT_ONLY = _re(r"\s*except\b[^:]*:\s*$")
_PASS_LINE = _re(r"\s*", "pass", r"\b")

# (suffix, pattern). An empty suffix matches every text file.
# Fragments keep this file from matching its own marker table.
_MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "",
        _re(
            r"#\s*",
            "noqa",
            r"\b|#\s*",
            "type",
            r":\s*",
            "ignore",
            r"\b|#\s*",
            "pragma",
            r":\s*",
            "no",
            r"\s+",
            "cover",
            r"\b",
        ),
    ),
    (
        "",
        _re(
            r"\b",
            "NOLINT",
            r"\b|",
            "cppcheck",
            r"-suppress\b|#",
            "pragma",
            r"\b[^;\n]*diagnostic\s+",
            "ignored",
        ),
    ),
    (
        "",
        _re(
            r"\b",
            "eslint",
            r"-disable\b|@",
            "ts-ignore",
            r"\b|@",
            "ts-expect-error",
            r"\b",
        ),
    ),
    (
        "",
        _re(
            r"@",
            "Suppress",
            r"\b|",
            "ktlint",
            r"-disable\b|",
            "swiftlint",
            r":disable\b",
        ),
    ),
    ("", _re(r"shellcheck\s+", "disable", r"\b")),
    (
        "",
        _re(
            r"pytest\.mark\.(?:",
            "skip",
            r"|",
            "xfail",
            r")\b|@",
            "Ignore",
            r"\b|@",
            "Disabled",
            r"\b|\.",
            "skip",
            r"\s*\(",
        ),
    ),
    (".py", _EXCEPT_PASS),
    (".cpp", _re(r"\b", "GTEST_SKIP", r"\b|\b", "DISABLED_")),
    (".cc", _re(r"\b", "GTEST_SKIP", r"\b|\b", "DISABLED_")),
    (".h", _re(r"\b", "GTEST_SKIP", r"\b|\b", "DISABLED_")),
    (".hpp", _re(r"\b", "GTEST_SKIP", r"\b|\b", "DISABLED_")),
    (".rs", _re(r"#\[", "allow", r"\b|#\[", "ignore", r"\b")),
    (
        ".lean",
        _re(
            r"\b(?:",
            "sorry",
            r"|",
            "admit",
            r"|",
            "native_decide",
            r"|",
            "axiom",
            r")\b",
        ),
    ),
    ("", _EMPTY_CATCH),
)
_BASELINE_NAMES = {"detekt-baseline.xml", "lint-baseline.xml"}
_ASSERTION = re.compile(
    r"\b(?:assert|ASSERT_|EXPECT_|XCTAssert|assertEquals|assertThat|shouldBe|require)\b"
)
# Used only while scanning profile.thresholds.yml on disk. A tracked path in
# the diff is always scanned, including one under build/.
_SKIP_PARTS = {".git", ".venv", "node_modules", "build", "build-host"}
# Exact repo-relative paths. A file with the same basename elsewhere is scanned.
_DEFAULT_EXEMPT = {
    "scripts/check_suppressions.py",
    "scripts/test_check_suppressions.py",
}


def parse_deviations(text: str) -> list[dict[str, str]]:
    """Parse the flat deviation entries this check needs."""
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in text.splitlines():
        matched = _ENTRY_ID.match(line)
        if matched:
            current = {"id": matched.group(1)}
            entries.append(current)
            continue
        if current is None:
            continue
        field = _ENTRY_FIELD.match(line)
        if field:
            current[field.group(1)] = field.group(2).strip("'\"")
    return entries


def parse_thresholds(text: str) -> dict[str, float]:
    """Read top-level numeric keys. Nested blocks are ignored."""
    values: dict[str, float] = {}
    for line in text.splitlines():
        matched = _THRESHOLD.match(line)
        if matched:
            values[matched.group(1)] = float(matched.group(2))
    return values


def lint_window_days(root: Path) -> int:
    """Smallest ``lint_exception_max_days`` in the tree, or 14."""
    found: list[int] = []
    for path in root.rglob("*profile.thresholds.yml"):
        if _SKIP_PARTS.intersection(path.parts):
            continue
        values = parse_thresholds(path.read_text(encoding="utf-8"))
        if "lint_exception_max_days" in values:
            found.append(int(values["lint_exception_max_days"]))
    return min(found) if found else 14


def added_and_removed(diff: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Return ``(added, removed)`` as ``(path, line)`` pairs.

    Removals keep the ``--- a/`` path. A deleted file (``+++ /dev/null``)
    does not attribute those lines to the previous file.
    """
    add_path = ""
    del_path = ""
    added: list[tuple[str, str]] = []
    removed: list[tuple[str, str]] = []
    for line in diff.splitlines():
        if line.startswith("+++ "):
            add_path = line[4:].removeprefix("b/")
        elif line.startswith("--- "):
            del_path = line[4:].removeprefix("a/")
        elif line.startswith("+") and add_path and add_path != "/dev/null":
            added.append((add_path, line[1:]))
        elif line.startswith("-") and del_path and del_path != "/dev/null":
            removed.append((del_path, line[1:]))
    return added, removed


def deleted_paths(diff: str) -> list[str]:
    """Paths removed from the tree (``+++ /dev/null``)."""
    old = ""
    found: list[str] = []
    for line in diff.splitlines():
        if line.startswith("--- a/"):
            old = line[6:]
        elif line.startswith("+++ /dev/null") and old and old not in found:
            found.append(old)
    return found


def _suffix(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    return name[dot:] if dot >= 0 else ""


def is_test_path(path: str) -> bool:
    """True when the path is a test file or lives under a test directory."""
    name = path.rsplit("/", 1)[-1]
    lowered = path.replace("\\", "/")
    if (
        "/test" in f"/{lowered}"
        or name.startswith("test_")
        or name.endswith("_test.py")
    ):
        return True
    return (
        "Test." in name
        or name.endswith((".spec.ts", ".spec.js"))
        or "androidTest" in lowered
    )


def _extra_labels(path: str, line: str) -> list[str]:
    labels: list[str] = []
    if is_test_path(path) and _SLEEP.search(line):
        labels.append("sleep")
    name = path.rsplit("/", 1)[-1]
    stripped = line.strip()
    if name in _BASELINE_NAMES and stripped and not stripped.startswith("<?"):
        labels.append("baseline")
    return labels


def marker_labels(path: str, line: str) -> list[str]:
    """Suppression labels on one added line."""
    suffix = _suffix(path)
    labels = [
        pattern.pattern
        for wanted, pattern in _MARKERS
        if wanted in ("", suffix) and pattern.search(line)
    ]
    return labels + _extra_labels(path, line)


def _review_problem(entry: dict[str, str], today: dt.date, max_days: int) -> str | None:
    if "epic" not in entry or "approved_by" not in entry:
        return "needs epic and approved_by"
    review = entry.get("review", "")
    try:
        review_date = dt.date.fromisoformat(review)
    except ValueError:
        return "needs a review date"
    if review_date < today:
        return "review date is past"
    if (review_date - today).days > max_days:
        return f"review date is more than {max_days} days away"
    return None


def _citation_problem(
    path: str,
    line: str,
    by_id: dict[str, dict[str, str]],
    today: dt.date,
    max_days: int,
) -> str | None:
    labels = marker_labels(path, line)
    if not labels:
        return None
    cited = _DEVIATION_CITE.search(line)
    if cited is None:
        return f"{path}: suppression has no deviation citation ({labels[0]})"
    entry = by_id.get(cited.group(1))
    if entry is None:
        return f"{path}: {cited.group(1)} is not in docs/guardrail-deviations.yml"
    reason = _review_problem(entry, today, max_days)
    if reason:
        return f"{path}: {cited.group(1)} {reason}"
    return None


def suppression_problems(
    added: list[tuple[str, str]],
    deviations: list[dict[str, str]],
    *,
    today: dt.date,
    max_days: int,
    exempt: set[str] | None = None,
) -> list[str]:
    """Problems for markers that lack a valid deviation citation."""
    skipped = _DEFAULT_EXEMPT if exempt is None else exempt
    by_id = {entry["id"]: entry for entry in deviations}
    problems: list[str] = []
    pending_except = False
    for path, line in added:
        if path.replace("\\", "/") in skipped:
            pending_except = False
            continue
        if pending_except and _PASS_LINE.match(line):
            problems.append(f"{path}: empty except/pass")
        pending_except = bool(_EXCEPT_ONLY.match(line))
        problem = _citation_problem(path, line, by_id, today, max_days)
        if problem:
            problems.append(problem)
    return problems


def weaker_change(key: str, old: float, new: float) -> bool:
    """True when the new number is a lower bar for a known key."""
    if _SMALLER_IS_WEAKER.search(key):
        return new < old
    if _LARGER_IS_WEAKER.search(key):
        return new > old
    return False


def threshold_problems(old_text: str, new_text: str, path: str) -> list[str]:
    """Numeric lowerings. A stricter number and an unknown key are allowed."""
    old = parse_thresholds(old_text)
    new = parse_thresholds(new_text)
    problems: list[str] = []
    for key, new_value in new.items():
        if key not in old:
            continue
        if weaker_change(key, old[key], new_value):
            problems.append(f"{path}: {key} lowered from {old[key]:g} to {new_value:g}")
    return problems


def deviation_gap_problems(old_text: str, new_text: str) -> list[str]:
    """New deviation entries must name an epic and an approver."""
    old_ids = {entry["id"] for entry in parse_deviations(old_text)}
    problems: list[str] = []
    for entry in parse_deviations(new_text):
        if entry["id"] in old_ids:
            continue
        if "epic" not in entry or "approved_by" not in entry:
            problems.append(
                f"docs/guardrail-deviations.yml: {entry['id']} needs epic and approved_by"
            )
    return problems


def assertion_advisories(
    added: list[tuple[str, str]], removed: list[tuple[str, str]]
) -> list[str]:
    """Advisory when a test file drops more assertions than it adds."""

    def counts(pairs: list[tuple[str, str]]) -> dict[str, int]:
        found: dict[str, int] = {}
        for path, line in pairs:
            if is_test_path(path) and _ASSERTION.search(line):
                found[path] = found.get(path, 0) + 1
        return found

    added_counts = counts(added)
    messages: list[str] = []
    for path, removed_count in counts(removed).items():
        if removed_count > added_counts.get(path, 0):
            messages.append(f"advisory: {path} removes assertions without replacements")
    return messages


def deleted_test_advisories(diff: str, removed: list[tuple[str, str]]) -> list[str]:
    """Advisory when a deleted test file carried assertions. Does not fail."""
    messages: list[str] = []
    for path in deleted_paths(diff):
        if not is_test_path(path):
            continue
        count = sum(
            1 for item, line in removed if item == path and _ASSERTION.search(line)
        )
        messages.append(f"advisory: deleted test file {path} had {count} assertions")
    return messages


def git_show(ref: str, path: str, root: Path) -> str:
    """File contents at ``ref``. A missing path is an empty file."""
    result = subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return ""
    return result.stdout


def git_diff(base: str, root: Path) -> str:
    """Three-dot diff from ``base`` to HEAD."""
    result = subprocess.run(
        ["git", "diff", "--unified=0", f"{base}...HEAD"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git diff failed")
    return result.stdout


def changed_paths(diff: str) -> list[str]:
    """Paths touched by the diff. A deleted path is omitted."""
    paths: list[str] = []
    for line in diff.splitlines():
        if (
            line.startswith("+++ b/")
            and line[6:] not in paths
            and line[6:] != "/dev/null"
        ):
            paths.append(line[6:])
    return paths


def _read(root: Path, path: str) -> str:
    file = root / path
    if not file.is_file():
        return ""
    return file.read_text(encoding="utf-8")


def evaluate(
    root: Path,
    base: str,
    *,
    today: dt.date | None = None,
    exempt: set[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Return ``(problems, advisories)`` for ``base...HEAD``."""
    diff = git_diff(base, root)
    added, removed = added_and_removed(diff)
    deviations_path = root / "docs" / "guardrail-deviations.yml"
    deviations_text = (
        deviations_path.read_text(encoding="utf-8") if deviations_path.is_file() else ""
    )
    problems = suppression_problems(
        added,
        parse_deviations(deviations_text),
        today=today or dt.date.today(),
        max_days=lint_window_days(root),
        exempt=exempt,
    )
    for path in changed_paths(diff):
        if path.endswith("profile.thresholds.yml"):
            problems.extend(
                threshold_problems(git_show(base, path, root), _read(root, path), path)
            )
        if path.endswith("guardrail-deviations.yml"):
            problems.extend(
                deviation_gap_problems(git_show(base, path, root), _read(root, path))
            )
    advisories = assertion_advisories(added, removed)
    advisories.extend(deleted_test_advisories(diff, removed))
    return problems, advisories


def _options(argv: list[str] | None) -> tuple[str, Path, list[str]]:
    """Read ``--base``, ``--root``, and repeated ``--exempt`` flags.

    Returns:
        The base ref, the repository root, and the extra exempt paths.

    Raises:
        SystemExit: ``--base`` was omitted.
    """
    items = list(sys.argv[1:] if argv is None else argv)
    base = ""
    root = Path(".")
    exempt: list[str] = []
    index = 0
    while index < len(items):
        item = items[index]
        nxt = items[index + 1] if index + 1 < len(items) else ""
        if item in {"--help", "-h"}:
            print(
                "usage: check_suppressions.py --base REF [--root PATH] [--exempt PATH]",
                file=sys.stderr,
            )
            raise SystemExit(0)
        if item == "--base" and nxt:
            base = nxt
            index += 2
        elif item.startswith("--base="):
            base = item.removeprefix("--base=")
            index += 1
        elif item == "--root" and nxt:
            root = Path(nxt)
            index += 2
        elif item.startswith("--root="):
            root = Path(item.removeprefix("--root="))
            index += 1
        elif item == "--exempt" and nxt:
            exempt.append(nxt)
            index += 2
        elif item.startswith("--exempt="):
            exempt.append(item.removeprefix("--exempt="))
            index += 1
        else:
            index += 1
    if not base:
        print("error: --base is required", file=sys.stderr)
        raise SystemExit(2)
    return base, root, exempt


def main(argv: list[str] | None = None) -> int:
    """CLI entry. Prints problems to stderr and advisories to stdout.

    Returns:
        Zero when every suppression cites a valid deviation.
    """
    base, root, extra = _options(argv)
    exempt = set(_DEFAULT_EXEMPT)
    exempt.update(extra)
    try:
        problems, advisories = evaluate(root.resolve(), base, exempt=exempt)
    except (RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for advisory in advisories:
        print(advisory)
    if problems:
        print("suppression check failed:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print("suppression check passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
