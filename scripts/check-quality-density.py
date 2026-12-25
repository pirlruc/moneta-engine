#!/usr/bin/env python3
"""Compare the radon, mypy, and pylint reports with the High tier of pydevops 4.1.0.

Run it from the Python project. The first argument is the directory with the reports.
"""

import json
import os
import re
import sys
from pathlib import Path

# scripts/quality_gates/config.py, High tier.
ANY_PER_KLOC = 1.0
MI_MIN = 40.0
MI_AVERAGE = 60.0
ISSUES_PER_KLOC = 5.0
_SKIP = (".venv", ".devops", ".github", "docs", "scripts")
_DOCSTRING = re.compile(r'^\s*"""[\s\S]*?"""[^\S\n]*$', re.MULTILINE)


def source_lines() -> int:
    """Count code lines the way cloc does: a docstring is a comment."""
    total = 0
    for path in Path().rglob("*.py"):
        if path.parts[0] in _SKIP:
            continue
        for raw in _DOCSTRING.sub("", path.read_text(encoding="utf-8")).splitlines():
            body = raw.strip()
            total += bool(body) and not body.startswith("#")
    return total


def complexity(report: Path, limit: int) -> list[str]:
    """List the functions above the limit."""
    return [
        f"cc {path} {item['name']} {item['complexity']}"
        for path, items in json.loads(report.read_text(encoding="utf-8")).items()
        for item in items
        if item["complexity"] > limit
    ]


def maintainability(report: Path) -> list[str]:
    """List the files below the minimum, and the average when it is too low."""
    scores = {
        path: info["mi"] for path, info in json.loads(report.read_text(encoding="utf-8")).items()
    }
    average = sum(scores.values()) / len(scores)
    print(f"mi average: {average:.2f} (limit >= {MI_AVERAGE})")
    bad = [f"mi {path} {score:.2f}" for path, score in scores.items() if score < MI_MIN]
    return bad if average >= MI_AVERAGE else [*bad, f"mi average {average:.2f}"]


def density(folder: Path) -> list[str]:
    """Compare Any expressions and pylint messages with the code size."""
    lines = source_lines()
    table = (folder / "mypy" / "any-exprs.txt").read_text(encoding="utf-8").splitlines()
    anys = next(int(row.split()[1]) for row in table if row.strip().startswith("Total"))
    issues = len(json.loads((folder / "pylint.json").read_text(encoding="utf-8")))
    any_rate, issue_rate = anys * 1000 / lines, issues * 1000 / lines
    print(f"any-exprs: {anys} / {lines} lines = {any_rate:.3f} per 1k (limit < {ANY_PER_KLOC})")
    print(f"pylint: {issues} issues = {issue_rate:.2f} per 1k (limit <= {ISSUES_PER_KLOC})")
    bad = [f"any density {any_rate:.3f}"] if any_rate >= ANY_PER_KLOC else []
    return bad if issue_rate <= ISSUES_PER_KLOC else [*bad, f"pylint density {issue_rate:.2f}"]


def main() -> int:
    """Print every failure and return the exit status."""
    folder = Path(sys.argv[1])
    bad = [
        *complexity(folder / "cc.json", int(os.environ["CC_MAX"])),
        *maintainability(folder / "mi.json"),
        *density(folder),
    ]
    if bad:
        print("\n".join(bad), file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
