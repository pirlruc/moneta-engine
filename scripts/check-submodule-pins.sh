#!/bin/sh
# SC-DEP-004: gitlink SHA must equal the peeled annotated tag named here.
# Token-free so a Dependabot gitsubmodule pull request fails closed on an untagged tip.
set -eu

ROOT="$(git rev-parse --show-toplevel)"
cd "${ROOT}"

# Peeled commit for annotated tag guardrails 1.23.0.
GR_TAG="1.23.0"
GR_EXPECT="dbf920f7bdf22f763221895a05be995aa1bb6bc5"

gr="$(git rev-parse 'HEAD:docs/guardrails')"
if [ "${gr}" != "${GR_EXPECT}" ]; then
	echo "SC-DEP-004: docs/guardrails gitlink ${gr} != ${GR_TAG} ${GR_EXPECT}" >&2
	exit 1
fi

echo "SC-DEP-004: docs/guardrails @ ${GR_TAG} (${GR_EXPECT})"

if [ -f scripts/setup-library-submodules.sh ]; then
	default="$(grep -E '^GUARDRAILS_REF=' scripts/setup-library-submodules.sh | sed 's/.*:-\([^}]*\)}.*/\1/')"
	if [ "${default}" != "${GR_TAG}" ]; then
		echo "SC-DEP-004: GUARDRAILS_REF default ${default} != ${GR_TAG}" >&2
		exit 1
	fi
	echo "SC-DEP-004: GUARDRAILS_REF default ${default}"
fi
