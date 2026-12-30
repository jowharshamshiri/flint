#!/bin/bash
# Shows that flint's Bazel takes the programs of scripts/programs.sh only if they are of the checkout's own sources (bazel/programs.bzl).
#
#   tests/deps/programs_test.sh
#
# A scratch workspace like flint's has files in place of the programs that rack builds. It proves and compiles nothing.
set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
ready_to_build

scratch=$(mktemp -d "${TMPDIR:-/tmp}/flint-programs.XXXXXX")
workspace=$scratch/workspace output_base=$scratch/output
scratch_bazel() { bazel_in "$workspace" --output_base="$output_base" "$@"; }
# Deletes the scratch folder, with the output base in it, and nothing else.
cleanup() {
  [ ! -f "$workspace/MODULE.bazel" ] || scratch_bazel shutdown 2> /dev/null || true
  chmod -R u+w "$scratch"
  rm -rf "$scratch"
}
trap cleanup EXIT

mkdir -p "$workspace/tests"
cp -r "$FLINT_ROOT"/{MODULE.bazel,MODULE.bazel.lock,deps.lock,rack.lock,rack-workspace.toml,REPO.bazel,.bazelrc,.bazelversion,BUILD.bazel,bazel,scripts,.flint,crates} "$workspace"
cp -r "$FLINT_ROOT"/tests/{probes,support} "$workspace/tests"
ln -s "$FLINT_ROOT/toolchain" "$workspace/toolchain"
programs=$workspace/.flint/programs

# refused PATTERN: Bazel has to refuse the programs, with a message that matches PATTERN.
refused() {
  local output
  ! output=$(scratch_bazel build @programs//:flint_supervisor @programs//:flint_worker 2>&1) || fail "not refused, but it has to be: $1"
  grep -qE "$1" <<< "$output" || { echo "$output" >&2; fail "refused, but not for this: $1"; }
  echo "refused, as it has to be: $(grep -m1 -oE "$1.*" <<< "$output")"
}
# made: programs of the sources as they are now.
made() {
  mkdir -p "$programs"
  echo a > "$programs/flint_supervisor"
  echo b > "$programs/flint_worker"
  echo c > "$programs/entropy"
  "$workspace/scripts/programs.sh" --sources > "$programs/sources"
}

echo "no programs"
rm -rf "$programs"
refused 'rack has not built flint.s programs for this checkout: run scripts/programs\.sh'

echo "programs of these sources"
made
scratch_bazel build @programs//:flint_supervisor @programs//:flint_worker @programs//:entropy

echo "a source that has changed since, one that is new, one of a probe, and another lock"
echo "// changed" >> "$workspace/crates/wire/src/lib.rt"
refused 'the crates have changed since rack built flint.s programs: run scripts/programs\.sh'
made
scratch_bazel build @programs//:flint_supervisor
echo "// new" > "$workspace/crates/js/compiler/src/new.rt"
refused 'the crates have changed since rack built flint.s programs'
made
scratch_bazel build @programs//:flint_supervisor
echo "// changed" >> "$workspace/tests/probes/frame/src/lib.rt"
refused 'the crates have changed since rack built flint.s programs'
made
echo >> "$workspace/rack.lock"
refused 'the crates have changed since rack built flint.s programs'
echo "flint's Bazel takes the programs of its own sources alone"
