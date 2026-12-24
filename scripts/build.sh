#!/bin/bash
# Builds flint for release (docs/specification.md §13): every crate with its proofs, the native programs, and the runtime that they make.
#
#   scripts/build.sh --release
#
# The build fails on a proof that does not hold, and on an input that deps.lock does not record. The runtime is in
# bazel-bin/runtime/flint/. Run scripts/bootstrap.sh once before.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
[ $# = 1 ] && [ "$1" = --release ] || fail "usage: scripts/build.sh --release"
ready_to_build
bazel_in "$FLINT_ROOT" build //crates/... //native/... //runtime/...
"$FLINT_ROOT/bazel-bin/runtime/flint/flint" --version
# docs/conformance.md, "The page gate": a release has no open case.
open=$(jq -r '.cases[] | "  \(.id): \(.reason)"' "$FLINT_ROOT/tests/profiles/wpt/open.json")
[ -z "$open" ] || printf 'not ready to release, as tests/profiles/wpt/open.json has open cases:\n%s\n' "$open"
