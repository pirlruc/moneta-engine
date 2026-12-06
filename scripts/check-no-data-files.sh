#!/bin/sh
# Fail when a tracked file looks like personal financial data.
set -eu

cd "$(git rev-parse --show-toplevel)"

git ls-files -z | python3 -c '
import sys

data_ext = (
    ".xls",
    ".xlsx",
    ".xlsb",
    ".csv",
    ".pdf",
    ".ofx",
    ".qif",
    ".sqlite",
    ".dump",
    ".moneta-rules.json",
)
marked = (".xls", ".xlsx", ".xlsb", ".csv", ".pdf", ".moneta-rules.json")
bad: list[str] = []
missing: list[str] = []
for item in sys.stdin.buffer.read().split(b"\0"):
    if not item:
        continue
    path = item.decode()
    if not path.endswith(data_ext):
        continue
    synthetic = path.startswith("tests/fixtures/synthetic/") or (
        "/tests/fixtures/synthetic/" in path
    )
    if not synthetic:
        bad.append(path)
        continue
    if path.endswith(marked) and b"SYNTHETIC-FIXTURE" not in open(path, "rb").read():
        missing.append(path)
if bad or missing:
    for path in bad:
        print(f"data file outside synthetic fixtures: {path}", file=sys.stderr)
    for path in missing:
        print(f"synthetic fixture missing SYNTHETIC-FIXTURE marker: {path}", file=sys.stderr)
    sys.exit(1)
print("no personal data files tracked")
'
