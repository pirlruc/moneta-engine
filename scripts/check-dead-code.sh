#!/bin/sh
# PY-QUAL-003: no dead code, and every member declares what it imports.
set -eu

cd "$(git rev-parse --show-toplevel)"
uv run --no-sync vulture
for member in contracts ingest classify api; do
	(cd "${member}" && uv run --no-sync deptry src)
done
