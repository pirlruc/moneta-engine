#!/bin/sh
# Run the commondevops jobs of a caller workflow locally, from the pinned commit
# (CI-008). A caller copies this file. Everything else comes from the pin.
#
# Usage: sh scripts/run-ops-local.sh .github/workflows/ci.yml [--only docs lint]
# Options: python3 run_ops_local.py --help
set -eu

WORKFLOW="${1:?usage: run-ops-local.sh WORKFLOW [options]}"
PINS="$(sed -n 's|.*uses: *pirlruc/commondevops/\.github/workflows/[^@]*@\([0-9a-f]\{40\}\).*|\1|p' "${WORKFLOW}" | sort -u)"
if [ "$(printf '%s\n' "${PINS}" | grep -c .)" -ne 1 ]; then
	echo "error: ${WORKFLOW} must pin commondevops at exactly one commit. Found: ${PINS:-none}" >&2
	exit 1
fi

TOOLS="${XDG_CACHE_HOME:-${HOME}/.cache}/commondevops-local/tools/${PINS}"
if [ ! -f "${TOOLS}/.git/complete" ]; then
	echo "==> fetch commondevops ${PINS}"
	mkdir -p "${TOOLS}"
	git -C "${TOOLS}" init -q
	git -C "${TOOLS}" fetch -q --depth 1 https://github.com/pirlruc/commondevops.git "${PINS}"
	git -C "${TOOLS}" checkout -q --detach FETCH_HEAD
	: >"${TOOLS}/.git/complete"
fi
exec uv run --no-project --python 3.13 --with pyyaml==6.0.3 python "${TOOLS}/scripts/run_ops_local.py" "$@"
