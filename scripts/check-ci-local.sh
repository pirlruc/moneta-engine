#!/bin/sh
# Local parity for the Python quality gates (CI-008).
set -eu

ROOT="$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)"
cd "${ROOT}"

uv sync --frozen --all-packages --group dev
docker compose -f docker-compose.test.yml up --wait --detach
uv run ruff format --check contracts ingest classify api
uv run ruff check contracts ingest classify api
uv run mypy -p moneta_contracts -p moneta_ingest -p moneta_classify -p moneta
uv run pylint contracts/src ingest/src classify/src api/src
uv run pytest -q
uv run interrogate --fail-under 95 contracts/src ingest/src classify/src api/src
uv run pydoclint contracts/src ingest/src classify/src api/src
uv run bandit -c pyproject.toml -r contracts/src ingest/src classify/src api/src -q
uv run python - <<'PY'
import json
import subprocess
import sys

roots = ["contracts/src", "ingest/src", "classify/src", "api/src"]
cc = json.loads(subprocess.check_output(["radon", "cc", "-j", "-s", *roots], text=True))
scores: list[int] = []


def walk(node: object) -> None:
    """Collect radon complexity integers."""
    if isinstance(node, dict):
        complexity = node.get("complexity")
        if isinstance(complexity, int):
            scores.append(complexity)
        for child in node.values():
            walk(child)
    elif isinstance(node, list):
        for child in node:
            walk(child)


walk(cc)
if scores:
    worst = max(scores)
    average = sum(scores) / len(scores)
    if worst > 8 or average > 5:
        sys.exit(f"cyclomatic complexity worst={worst} avg={average:.2f}")

mi = json.loads(subprocess.check_output(["radon", "mi", "-j", *roots], text=True))
indexes: list[float] = []


def walk_mi(node: object) -> None:
    """Collect radon maintainability indexes."""
    if isinstance(node, dict):
        value = node.get("mi")
        if isinstance(value, (int, float)):
            indexes.append(float(value))
        for child in node.values():
            walk_mi(child)
    elif isinstance(node, list):
        for child in node:
            walk_mi(child)


walk_mi(mi)
if indexes:
    lowest = min(indexes)
    mean = sum(indexes) / len(indexes)
    if lowest < 40 or mean < 60:
        sys.exit(f"maintainability lowest={lowest:.2f} avg={mean:.2f}")
print(f"radon ok blocks={len(scores)} files={len(indexes)}")
PY
uv run pip-audit
sh scripts/check-no-data-files.sh
sh scripts/check-submodule-pins.sh
echo "local CI ok"
