#!/bin/sh
# Local parity for the workflows (CI-008). It runs what CI runs, with the scripts of the pinned
# commits, in parts that share no file or port. A job that cannot run here prints
# `skipped: <job> (reason)`, and the run fails when a job below is neither run nor named.
# The first marker is the jobs of ci.yml (GS-CI-008). The second is the jobs of the other workflows.
# ci-jobs: python-quality dead-code
# other-jobs: required openapi-diff docs policy pins scaffold-verify threshold-drift suppressions migration image-guard lint build scan compose-smoke publish cleanup version-preflight version supply-chain images release release-digests dependency-review codeql scorecard published-image deviation-reminder eol-watch
set -eu

ROOT="$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)"
cd "${ROOT}"

# Outside the tree, so that no linter of this repository reads the tools.
CACHE="${XDG_CACHE_HOME:-${HOME}/.cache}/moneta-engine-ci"
LOGS="${CACHE}/logs"
mkdir -p "${LOGS}"
# Two worktrees share the test server, the image name, and the memory, so one gate runs at a time.
exec 9>"${CACHE}/lock"
flock 9

GITLEAKS_IMAGE=ghcr.io/gitleaks/gitleaks@sha256:b109bc5f8f76a38196a3e413704fc5b9e3c32360bce4e4b603bd6f45b3721dbb
IMAGE=moneta-engine:local
SMOKE_IMAGE=moneta-engine:smoke

# The commit that the workflows pin for one repository. It has to be the only one.
pin_of() {
	pins="$(sed -n "s|.*uses: *pirlruc/$1/\.github/workflows/[^@]*@\([0-9a-f]\{40\}\).*|\1|p" .github/workflows/*.yml | sort -u)"
	if [ "$(printf '%s\n' "${pins}" | grep -c .)" -ne 1 ]; then
		echo "error: the workflows must pin $1 at exactly one commit. Found: ${pins:-none}" >&2
		exit 1
	fi
	echo "${pins}"
}

# Fetch a repository at its pinned commit into the cache and print the folder.
checkout_pin() {
	pin="$(pin_of "$1")"
	dest="${CACHE}/$1-${pin}"
	if [ "$(git -C "${dest}" rev-parse HEAD 2>/dev/null || true)" != "${pin}" ]; then
		rm -rf "${dest}"
		mkdir -p "${dest}"
		git -C "${dest}" init -q
		git -C "${dest}" fetch -q --depth 1 "https://github.com/pirlruc/$1.git" "${pin}"
		git -C "${dest}" checkout -q --detach FETCH_HEAD
	fi
	echo "${dest}"
}

RAN=""
SKIPPED=""
ran() {
	RAN="${RAN} $*"
}
skipped() {
	echo "skipped: $1 ($2)"
	SKIPPED="${SKIPPED} $1"
}

echo "==> base branch and pinned tools"
# Every comparison with the base needs the base as GitHub has it.
git fetch --quiet origin main
COMMON="$(checkout_pin commondevops)"
CONTAINER="$(checkout_pin containerdevops)"
PYDEVOPS="$(checkout_pin pydevops)"
# The hash-locked tools of commondevops: the YAML parser, and semgrep.
VENV="${CACHE}/venv-$(pin_of commondevops)"
if [ ! -f "${VENV}/complete" ]; then
	uv venv -q --clear --python 3.13 "${VENV}"
	VIRTUAL_ENV="${VENV}" uv pip install -q --no-deps --require-hashes \
		-r "${COMMON}/scripts/requirements.txt"
	VIRTUAL_ENV="${VENV}" uv pip install -q --require-hashes -r "${COMMON}/scripts/scaffold-requirements.txt"
	: >"${VENV}/complete"
fi

ops_and_release() {
	# docs, policy, pins, scaffold-verify, threshold-drift, suppressions, migration,
	# and version-preflight, from the pinned reusable workflows. It names the steps it cannot run.
	sh scripts/run-ops-local.sh .github/workflows/ops.yml
	sh scripts/run-ops-local.sh .github/workflows/release.yml
}

secrets_sast() {
	# The history of every branch, as the hosted gitleaks step reads it.
	git_common="$(git rev-parse --path-format=absolute --git-common-dir)"
	docker run --rm -u "$(id -u):$(id -g)" -v "${ROOT}:${ROOT}:ro" -v "${git_common}:${git_common}:ro" -w "${ROOT}" \
		"${GITLEAKS_IMAGE}" detect --source . --config .gitleaks.toml --no-banner --redact
	"${VENV}/bin/semgrep" scan --quiet --error --severity ERROR --config p/python \
		--config "${PYDEVOPS}/.github/config/semgrep/python-custom.yml" .
}

lint_gates() {
	set -- contracts/src ingest/src classify/src api/src
	uv run --no-sync ruff format --check contracts ingest classify api
	uv run --no-sync ruff check contracts ingest classify api
	uv run --no-sync mypy -p moneta_contracts -p moneta_ingest -p moneta_classify -p moneta
	uv run --no-sync interrogate -q --fail-under 95 "$@"
	uv run --no-sync pydoclint -q "$@"
	uv run --no-sync bandit -q -c pyproject.toml -r "$@"
	sh scripts/check-dead-code.sh
	uv run --no-sync pip-audit
}

pylint_gate() {
	uv run --no-sync pylint contracts/src ingest/src classify/src api/src
}

density_gates() {
	# The High tier of pydevops: complexity, maintainability, Any, and issues for each 1000 lines.
	# The shared workflow reads every Python file, the scripts included. It has no submodules.
	reports="${CACHE}/reports"
	mkdir -p "${reports}"
	uv run --no-sync mypy . --exclude '(\.devops|\.venv|\.cache|docs/guardrails|\.github/scaffold)' --any-exprs-report "${reports}/mypy"
	PYTHONPATH=api/tests uv run --no-sync pylint contracts ingest classify api --output-format=json --exit-zero >"${reports}/pylint.json"
	uv run --no-sync radon cc contracts ingest classify api -s -j >"${reports}/cc.json"
	uv run --no-sync radon mi contracts ingest classify api -s -j >"${reports}/mi.json"
	CC_MAX="$(python3 scripts/read-threshold.py docs/guardrails/python/profile.thresholds.yml max_cyclomatic_complexity)" \
		uv run --no-sync python scripts/check-quality-density.py "${reports}"
}

test_gates() {
	for tests in contracts/tests ingest/tests classify/tests; do
		uv run --no-sync python "${PYDEVOPS}/scripts/hypothesis_profile_check.py" ci "${tests}"
	done
	uv run --no-sync pytest -q --hypothesis-profile ci
}

contract_gate() {
	# openapi.yml runs the same pinned script.
	uv run --no-sync python scripts/export-openapi.py "${CACHE}/openapi.json"
	diff openapi.json "${CACHE}/openapi.json"
	git show "$(git merge-base origin/main HEAD):openapi.json" >"${CACHE}/openapi-base.json"
	bash "${COMMON}/scripts/openapi-diff.sh" "${CACHE}/openapi-base.json" "${ROOT}/openapi.json"
}

image_gates() {
	docker build -q -t "${IMAGE}" .
	# hadolint, base image age, structure test, size, dive, dockle, trivy, syft, and grype.
	DOCKLE_ACCEPT_FILES=settings.py bash "${CONTAINER}/scripts/check-container-local.sh" \
		--dockerfile "${ROOT}/Dockerfile" --context "${ROOT}" --size-class application \
		--image "${IMAGE}" --structure-test "${ROOT}/container-structure-test.yml"
	# The step above scans only the language packages. The scan job also reads the packages of the
	# distribution, so scan them here as well.
	scan="$(mktemp -d)"
	daemon="${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}"
	tools="${XDG_CACHE_HOME:-${HOME}/.cache}/containerdevops-local/tools/.local/bin"
	export PATH="${tools}:${PATH}" IMAGE RESULTS_DIR="${scan}" PKG_TYPES=os,library SEV=high
	DOCKER_HOST="${daemon}" bash "${CONTAINER}/scripts/scan-image.sh" syft
	bash "${CONTAINER}/scripts/scan-image.sh" grype
	rm -rf "${scan}"
	# The compose-smoke job of container.yml. It runs after the build above, so that the two
	# builds do not run at once, and on a tag that only this step writes.
	docker build -q -t "${SMOKE_IMAGE}" .
	sh scripts/smoke-compose.sh "${SMOKE_IMAGE}"
}

workflow_lint() {
	actionlint
	sh scripts/check-no-data-files.sh
	shellcheck scripts/*.sh
	sh scripts/check-submodule-pins.sh
}

# Each part writes its own log. The logs print in order, and one failed part fails the run.
uv sync -q --frozen --all-packages --group dev
# The tests and the migration check share this server, each with its own database.
docker compose -f docker-compose.test.yml up --quiet-pull --wait --detach

echo "==> every check, at the same time"
PARTS="ops_and_release secrets_sast lint_gates pylint_gate density_gates test_gates contract_gate image_gates workflow_lint"
pids=""
for part in ${PARTS}; do
	(
		set -eu
		"${part}"
	) >"${LOGS}/${part}.log" 2>&1 &
	pids="${pids} ${part}:$!"
done
broken=""
for entry in ${pids}; do
	wait "${entry##*:}" || broken="${broken} ${entry%%:*}"
	echo "==> ${entry%%:*}"
	cat "${LOGS}/${entry%%:*}.log"
done
if [ -n "${broken}" ]; then
	echo "failed:${broken} (logs in ${LOGS})" >&2
	exit 1
fi

ran python-quality dead-code openapi-diff docs policy pins scaffold-verify threshold-drift suppressions migration
ran lint build scan compose-smoke version-preflight

echo "==> jobs that only GitHub or a schedule can run"
skipped required "an aggregate of GitHub job results"
skipped image-guard "runs only on a Dependabot pull request"
skipped publish "pushes and signs the image on a tag. The arm64 build and its structure test run only there"
skipped cleanup "deletes the handoff tag from the registry"
skipped version "a one-line output of the tag, which only a tag push has"
skipped supply-chain "needs the code scanning upload of a tag run"
skipped images "calls container.yml on a tag. Its jobs are run or named here"
skipped release "needs contents: write on a tag"
skipped release-digests "needs the published image and contents: write"
skipped dependency-review "needs the pull request diff from the GitHub API"
skipped codeql "needs the code scanning upload"
skipped scorecard "needs the GitHub API and runs on the default branch"
skipped published-image "weekly: scans the published image and uploads to code scanning"
skipped deviation-reminder "weekly: writes issues"
skipped eol-watch "weekly: reads endoflife.date and writes issues"

echo "==> every job of the workflows is run or named above"
PATH="${VENV}/bin:${PATH}" sh .github/scaffold/scripts/check-ci-jobs.sh .
"${VENV}/bin/python" - "${RAN}" "${SKIPPED}" <<'PY'
import pathlib
import sys

import yaml

handled = set(sys.argv[1].split()) | set(sys.argv[2].split())
lines = pathlib.Path("scripts/check-ci-local.sh").read_text(encoding="utf-8").splitlines()
listed = set()
for marker in ("# ci-jobs: ", "# other-jobs: "):
    listed |= set(next(line for line in lines if line.startswith(marker)).removeprefix(marker).split())
found = {
    job
    for path in pathlib.Path(".github/workflows").glob("*.yml")
    for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
}
problems = sorted(found ^ listed) + sorted(listed - handled)
if problems:
    sys.exit("jobs that are not in a marker, or not run or named: " + " ".join(problems))
print(f"{len(found)} job names: {len(set(sys.argv[1].split()))} run, {len(set(sys.argv[2].split()))} named as skipped")
PY

echo "==> check-ci-local passed"
