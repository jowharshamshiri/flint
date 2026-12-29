#!/bin/bash
# Runs all of flint's tests (docs/specification.md §13, §14): the crates' with their contracts, those of the processes and of pages, the
# profiles of Test262 and WPT, isolation, the package, and the
# workloads of §11.
#
#   scripts/test.sh --all
#
# Among them are the runs that Bazel leaves out of `//...` because they are long or measure this host (the tag `manual`). All is built first,
# with its proofs, and no test runs if that fails: many measure time, which a proof beside them would blur. Then every test runs, whichever
# fails before it, and the script fails if any did. The checkout has to have no uncommitted change, since the package's tests build it.
# FLINT_CPUS caps the cases of Test262 that run at once; the result of each is in FLINT_CACHE/logs/test262.tsv. Each has 180 seconds:
# the limit is there to end a case that never would, and the longest, which decode every character of 4 bytes, take over 60 on a busy host. The workloads
# are measured last (scripts/workloads.sh), on the archive that the package's tests had, and are in FLINT_CACHE/logs/workloads.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
[ $# = 1 ] && [ "$1" = --all ] || fail "usage: scripts/test.sh --all"
ready_to_build
need_rack
unchanged

failed=()
run() {
  echo "== $1"
  "${@:2}" || failed+=("$1")
}
run "the third-party notices" "$FLINT_ROOT/tests/notices/notices_test.sh"
run "an unrecorded dependency is refused" "$FLINT_ROOT/tests/deps/unrecorded_test.sh"
run "checkouts that share a cache keep each other's files" "$FLINT_ROOT/tests/deps/shared_files_test.sh"
run "a snapshot that is not what deps.lock says is refused" "$FLINT_ROOT/tests/deps/snapshots_test.sh"
run "a can of rack.lock that is not what flint's Bazel has is refused" "$FLINT_ROOT/tests/deps/rack_cans_test.sh"
run "the members of rack's workspace" "$FLINT_ROOT/tests/deps/members_test.sh"
run "rack's members are built in the order of their use" "$FLINT_ROOT/tests/deps/each_member_test.sh"
run "programs that are not of the checkout's sources are refused" "$FLINT_ROOT/tests/deps/programs_test.sh"
each_member build || fail "rack did not build flint's crates, so no test of them can run"
run "the tests of the crates that rack builds" each_member test
"$FLINT_ROOT/scripts/programs.sh" || fail "rack did not build flint's programs, so no test of the runtime can run"
asked=$(bazel_in "$FLINT_ROOT" query --output=label 'attr(tags, "\bmanual\b", tests(//...))')
mapfile -t asked <<< "$asked"
[ -n "${asked[0]}" ] || fail "Bazel finds no test with the tag manual: this script reads the tags wrongly"
all=(--keep_going --workspace_status_command="$FLINT_ROOT/scripts/status.sh" -- //... "${asked[@]}")
echo "== the build, with every proof"
bazel_in "$FLINT_ROOT" build "${all[@]}" || fail "the build failed, so its tests did not run$([ ${#failed[@]} = 0 ] || printf '; failed before: %s' "${failed[*]}")"
run "Bazel's tests" bazel_in "$FLINT_ROOT" test "${all[@]}"
mkdir -p "$FLINT_CACHE/logs"
run "Test262" bazel_in "$FLINT_ROOT" run //tests/test262:run -- "$FLINT_CACHE/logs/test262.tsv" --jobs "${FLINT_CPUS:-$(nproc)}" --timeout 180
measure() {
  local folder=$FLINT_CACHE/workloads name
  name=flint-$(release_version)-linux-x86_64
  rm -rf "$folder"
  mkdir -p "$folder"
  tar --zstd -xf "$FLINT_ROOT/bazel-bin/package/package/$name.tar.zst" -C "$folder" &&
    "$FLINT_ROOT/scripts/workloads.sh" "$folder/$name/flint" "$FLINT_CACHE/logs/workloads"
}
run "the workloads" measure
[ ${#failed[@]} = 0 ] || fail "failed: $(printf '%s; ' "${failed[@]}")"
echo "all tests passed"
