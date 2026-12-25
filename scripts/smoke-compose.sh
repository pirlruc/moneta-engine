#!/bin/sh
# Start the product from compose.yaml and run every documented command against a built image.
# Usage: sh scripts/smoke-compose.sh [IMAGE]. The image is not built here.
# It makes a project, a volume, and a folder of its own, and removes them. All data is synthetic.
set -eu

ROOT="$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)"
cd "${ROOT}"

secret() {
	od -An -N32 -tx1 /dev/urandom | tr -d ' \n'
}

MONETA_IMAGE="${1:-moneta-engine:local}"
MONETA_DB_PASSWORD="$(secret)"
MONETA_SESSION_SECRET="$(secret)"
MONETA_IDENTIFIER_KEY="$(secret)"
# Any free port.
MONETA_PORT=0
export MONETA_IMAGE MONETA_DB_PASSWORD MONETA_SESSION_SECRET MONETA_IDENTIFIER_KEY MONETA_PORT
# A range of its own, so that a running product on this host keeps its network.
range="10.$(($$ % 200 + 20)).$(($$ % 250))"
MONETA_EDGE_SUBNET="${range}.0/24"
MONETA_EDGE_GATEWAY="${range}.1"
export MONETA_EDGE_SUBNET MONETA_EDGE_GATEWAY
# Nothing from the shell of the caller: the compose file derives the proxy from the gateway.
unset MONETA_TRUSTED_PROXIES

docker image inspect "${MONETA_IMAGE}" >/dev/null

# Below the home folder, which Docker Desktop shares with containers.
mkdir -p "${XDG_CACHE_HOME:-${HOME}/.cache}"
WORK="$(mktemp -d "${XDG_CACHE_HOME:-${HOME}/.cache}/moneta-smoke.XXXXXX")"
PROJECT="moneta-smoke-$$"

dc() {
	docker compose --project-name "${PROJECT}" --env-file /dev/null --file "${ROOT}/compose.yaml" "$@"
}

cleanup() {
	status=$?
	if [ "${status}" -ne 0 ]; then
		dc logs --no-color --tail 40 >&2 || true
	fi
	dc down --volumes --remove-orphans >/dev/null 2>&1 || true
	rm -rf "${WORK}"
	exit "${status}"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

fail() {
	echo "failed: $*" >&2
	exit 1
}

# expect STATUS TEXT COMMAND...: the command ends with that status and prints that text.
expect() {
	want=$1
	text=$2
	shift 2
	got=0
	"$@" >"${WORK}/out" 2>&1 || got=$?
	if [ "${got}" -ne "${want}" ] || ! grep -q -- "${text}" "${WORK}/out"; then
		cat "${WORK}/out" >&2
		fail "expected status ${want} and '${text}', got ${got}: $*"
	fi
	echo "ok ${want} ${text}"
}

# run ARGS...: one command of the image, in a container of its own, with no input.
run() {
	dc run --rm -T --no-deps api "$@" </dev/null
}

# with_password PASSWORD ARGS...: the same, with a password on standard input.
with_password() {
	typed=$1
	shift
	printf '%s\n' "${typed}" | dc run --rm -T --no-deps api "$@"
}

health() {
	docker inspect --format '{{.State.Health.Status}}' "$(dc ps --quiet "$1")"
}

# request STATUS PATH [CURL ARGS...]: the API answers with that status.
request() {
	want=$1
	path=$2
	shift 2
	# The published port can open a moment after the service is healthy.
	got="$(curl -s --retry 5 --retry-delay 1 --retry-all-errors -o "${WORK}/body" -w '%{http_code}' \
		"$@" "http://${ADDRESS}${path}")" || fail "${path} gave no answer: curl status $?"
	[ "${got}" = "${want}" ] || fail "${path} answered ${got}, not ${want}"
	echo "ok ${want} ${path}"
}

# sign_in NAME PASSWORD STATUS: the session cookie of a good sign-in is kept for that name.
sign_in() {
	request "$3" /api/v1/auth/login -D "${WORK}/headers" -H 'Content-Type: application/json' \
		--data "{\"username\":\"$1\",\"password\":\"$2\"}"
	sed -n 's/^set-cookie: \(__Host-moneta_session=[^;]*\).*/\1/Ip' "${WORK}/headers" >"${WORK}/cookie-$1"
}

me() {
	request "$2" /api/v1/auth/me -H "Cookie: $(cat "${WORK}/cookie-$1")"
}

FIRST="$(secret)"
SECOND="$(secret)"

echo "==> database and migrations"
dc up --detach --wait --quiet-pull db
expect 6 migrations_pending run db check
expect 6 migrations_pending run worker
expect 6 migrations_pending run serve
expect 0 at_head run db upgrade
expect 0 at_head run db check
expect 0 at_head run db upgrade

echo "==> users"
expect 4 no_user run serve
expect 0 created with_password "${FIRST}" user create ada
expect 0 created with_password "${FIRST}" user create bia
expect 4 user_exists with_password "${FIRST}" user create ada
expect 4 password_length with_password short user create cid
expect 2 'takes a username' run user create cid not-read-from-here

echo "==> serve and worker, both healthy"
dc up --detach --wait
[ "$(health api)" = healthy ] || fail "api is $(health api)"
[ "$(health worker)" = healthy ] || fail "worker is $(health worker)"
ADDRESS="$(dc port api 8080)"
sign_in ada "${FIRST}" 200
me ada 200
request 200 /api/v1/ready -H "Cookie: $(cat "${WORK}/cookie-ada")"
sign_in bia "${FIRST}" 200
# A proxy on this host is believed: an unlisted peer that sends the header is logged.
request 200 /api/v1/auth/me -H "Cookie: $(cat "${WORK}/cookie-ada")" -H 'X-Forwarded-For: 203.0.113.7'
request 401 /api/v1/auth/login -H 'X-Forwarded-For: 203.0.113.7' -H 'Content-Type: application/json' \
	--data '{"username":"nobody","password":"not the password"}'
dc logs --no-color api >"${WORK}/out" 2>&1
! grep -q forwarded_header_ignored "${WORK}/out" || fail "the gateway is not a trusted proxy"
echo "ok trusted proxy"
dc exec -T worker moneta worker --check || fail "worker --check in the worker"
echo "ok 0 worker --check"
expect 1 worker_not_alive run worker --check

echo "==> disable and reset a password"
expect 0 disabled run user disable bia
me bia 401
sign_in bia "${FIRST}" 403
expect 4 unknown_user run user disable nobody
expect 4 last_active_user run user disable ada
expect 0 password_reset with_password "${SECOND}" user reset-password ada
me ada 401
sign_in ada "${SECOND}" 200

echo "==> legacy workbook"
uv run --no-sync python - "${WORK}/book.xlsx" <<'PY'
import sys
from pathlib import Path

from moneta_ingest.synthetic_legacy import bank_row, bank_sheet, render

rows = tuple(bank_row(day, -1.5, detail="TESTE") for day in ("02-01-2024", "05-01-2024"))
Path(sys.argv[1]).write_bytes(render((bank_sheet(rows),)))
PY
chmod 755 "${WORK}"
chmod 644 "${WORK}/book.xlsx"
book() {
	dc run --rm -T --no-deps --volume "${WORK}/book.xlsx:/data/book.xlsx:ro" api "$@" </dev/null
}
expect 0 'joint corrected' book parity-report /data/book.xlsx
expect 0 'table tbConta 2' book legacy-check /data/book.xlsx
expect 0 'scopes 1' book migrate-legacy /data/book.xlsx
expect 0 'registered 2' book migrate-legacy /data/book.xlsx --apply --user ada
expect 4 unknown_user book migrate-legacy /data/book.xlsx --apply --user ghost

echo "==> clean stop and a second start"
worker="$(dc ps --quiet worker)"
dc stop worker api
code="$(docker inspect --format '{{.State.ExitCode}}' "${worker}")"
[ "${code}" = 0 ] || fail "the worker ended with ${code} after SIGTERM"
echo "ok 0 worker after SIGTERM"
dc up --detach --wait
ADDRESS="$(dc port api 8080)"
sign_in ada "${SECOND}" 200

echo "==> smoke-compose passed"
