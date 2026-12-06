#!/bin/sh
# SC-DEP-004: gitlink SHA must equal the peeled annotated tag named here.
set -eu

ROOT="$(git rev-parse --show-toplevel)"
cd "${ROOT}"

if git rev-parse --verify HEAD >/dev/null 2>&1; then
	rev() { git rev-parse "HEAD:$1"; }
else
	rev() { git rev-parse ":$1"; }
fi

check() {
	path="$1"
	tag="$2"
	expect="$3"
	got="$(rev "${path}")"
	if [ "${got}" != "${expect}" ]; then
		echo "SC-DEP-004: ${path} gitlink ${got} != ${tag} ${expect}" >&2
		exit 1
	fi
	echo "SC-DEP-004: ${path} @ ${tag} (${expect})"
}

check docs/guardrails 1.19.1 3d404035e428b60c5f1e942411cfd5058215aa2f
check .github/scaffold 1.18.0 a9a98af5448e5fafdb9965ab3c6677c86f3fdf39
