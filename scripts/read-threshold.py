#!/usr/bin/env python3
"""Print one numeric gate from a guardrails profile file."""

import sys
from pathlib import Path


def read_threshold(path: Path, key: str) -> str:
    """Return the raw value of one ``key:`` line.

    Args:
        path: ``profile.thresholds.yml`` to read.
        key: Threshold name.

    Returns:
        The value text, without a comment.
    """
    for line in path.read_text(encoding="utf-8").splitlines():
        body = line.split("#", 1)[0].strip()
        if body.startswith(f"{key}:"):
            return body.split(":", 1)[1].strip()
    raise SystemExit(f"missing {key} in {path}")


def main() -> None:
    """Print ``sys.argv[2]`` from the file in ``sys.argv[1]``."""
    if len(sys.argv) != 3:
        raise SystemExit("usage: read-threshold.py <profile.thresholds.yml> <key>")
    print(read_threshold(Path(sys.argv[1]), sys.argv[2]))


if __name__ == "__main__":
    main()
