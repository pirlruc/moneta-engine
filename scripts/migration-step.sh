#!/bin/bash
# One step of the migration round trip (APP-SQL-001), for common-migration and for the local gate.
# The workflow runs it in the tree whose migrations apply, from the script of the current tree:
#   bash "${CURRENT_TREE}/scripts/migration-step.sh" upgrade|downgrade|seed|counts|revision|setup
# CURRENT_TREE is the current tree. TARGET_REVISION is the revision for the downgrade.
# DATABASE_URL names a database that setup drops and creates on the test Postgres of Compose.
set -euo pipefail

: "${CURRENT_TREE:?CURRENT_TREE names the current tree}"
UV="${CURRENT_TREE}/.uv-venv/bin/uv"
ROWS="${CURRENT_TREE}/scripts/migration_rows.py"
# The tree of an old release has no .python-version, and uv would then take the newest Python.
export UV_PYTHON=3.13
export DATABASE_URL="${DATABASE_URL:-postgresql+psycopg://moneta:moneta@127.0.0.1:54329/moneta_migration}"

# Runs in the current tree, so a tree from an old release needs none of the helper files.
rows() {
	"${UV}" run --frozen --no-dev --all-packages --project "${CURRENT_TREE}" python "${ROWS}" "$1"
}

case "${1:-}" in
setup)
	# The local gate has already started this server, and its port can be used only once.
	if ! (exec 3<>/dev/tcp/127.0.0.1/54329) 2>/dev/null; then
		docker compose -f "${CURRENT_TREE}/docker-compose.test.yml" up --wait -d
	fi
	# UV_BOOTSTRAP is a uv of the host that makes the virtual environment where python3-venv is
	# missing. The uv that runs the migrations is the one with the hashes in either case.
	if [[ -n "${UV_BOOTSTRAP:-}" ]]; then
		"${UV_BOOTSTRAP}" venv -q --clear "${CURRENT_TREE}/.uv-venv"
		"${UV_BOOTSTRAP}" pip install -q --python "${CURRENT_TREE}/.uv-venv" --require-hashes -r "${CURRENT_TREE}/scripts/uv-requirements.txt"
	else
		python3 -m venv "${CURRENT_TREE}/.uv-venv"
		"${CURRENT_TREE}/.uv-venv/bin/pip" install -q --require-hashes -r "${CURRENT_TREE}/scripts/uv-requirements.txt"
	fi
	"${UV}" sync --frozen --no-dev --all-packages --project "${CURRENT_TREE}"
	rows reset
	;;
upgrade)
	"${UV}" run --frozen --no-dev --all-packages alembic upgrade head
	;;
downgrade)
	"${UV}" run --frozen --no-dev --all-packages alembic downgrade "${TARGET_REVISION:-base}"
	;;
seed | counts | revision)
	rows "$1"
	;;
*)
	echo "usage: migration-step.sh setup|upgrade|downgrade|seed|counts|revision" >&2
	exit 2
	;;
esac
