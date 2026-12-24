#!/bin/bash
# Runs all of flint's tests (docs/specification.md §13, §14): the crates' with their contracts, those of the processes and of pages, the
# profiles of Test262 and WPT, isolation, the budgets, and the package.
#
#   scripts/test.sh --all
#
# Among them are the runs that Bazel leaves out of `//...` because they are long or measure this host (the tag `manual`). Every test runs,
# whichever fails before it, and the script fails if any did. The checkout has to have no uncommitted change, since the package's tests
# build it.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
[ $# = 1 ] && [ "$1" = --all ] || fail "usage: scripts/test.sh --all"
ready_to_build
unchanged

failed=()
run() {
  echo "== $1"
  "${@:2}" || failed+=("$1")
}
run "the third-party notices" "$FLINT_ROOT/tests/notices/notices_test.sh"
run "an unrecorded dependency is refused" "$FLINT_ROOT/tests/deps/unrecorded_test.sh"
asked=$(bazel_in "$FLINT_ROOT" query --output=label 'attr(tags, "\bmanual\b", tests(//...))')
mapfile -t asked <<< "$asked"
[ -n "${asked[0]}" ] || fail "Bazel finds no test with the tag manual: this script reads the tags wrongly"
run "Bazel's tests" bazel_in "$FLINT_ROOT" test --keep_going --workspace_status_command="$FLINT_ROOT/scripts/status.sh" -- //... "${asked[@]}"
[ ${#failed[@]} = 0 ] || fail "failed: $(printf '%s; ' "${failed[@]}")"
echo "all tests passed"
