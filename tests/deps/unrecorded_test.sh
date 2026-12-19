#!/bin/bash
# Shows that flint's build refuses a dependency that deps.lock does not record.
#
#   tests/deps/unrecorded_test.sh
#
# It edits a scratch copy of flint's Bazel workspace, with this machine's settings, in two ways, and expects each
# to be refused:
#   - an http_archive of a real, intact archive that deps.lock does not record, with Bazel's lock file updated as a
#     developer would: the build may not download it;
#   - a bazel_dep on a module that the locked graph lacks: the build refuses a lock file that would change, and
#     updating the lock file may not download the module's registry files.
# The unedited copy has to resolve and fetch first, so that a refusal is the edit's doing. The builds stop after
# fetching and analysis (--nobuild): that is where a dependency is taken. Run scripts/bootstrap.sh first.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
[ -x "$TOOLS/bazel" ] && [ -f "$FLINT_ROOT/.flint/bazelrc" ] || fail "run scripts/bootstrap.sh first"

scratch=$(mktemp -d "$FLINT_CACHE/unrecorded.XXXXXX")
cleanup() {
  if [ -f "$scratch/MODULE.bazel" ]; then
    output_base=$(bazel_in "$scratch" info output_base 2> /dev/null || true)
    bazel_in "$scratch" shutdown 2> /dev/null || true
    [ -z "$output_base" ] || rm -rf "$output_base"
  fi
  rm -rf "$scratch"
}
trap cleanup EXIT

# A workspace like flint's, with its module, both lock files, settings and toolchain.
copy() {
  rm -rf "$scratch"/{*,.[!.]*}
  cp -r "$FLINT_ROOT"/{MODULE.bazel,MODULE.bazel.lock,deps.lock,REPO.bazel,.bazelrc,.bazelversion,BUILD.bazel,bazel,.flint,crates} "$scratch"
  ln -s "$FLINT_ROOT/toolchain" "$scratch/toolchain"
}

# refused PATTERN COMMAND...: the Bazel command has to fail, with a message that matches PATTERN.
refused() {
  local pattern=$1 output
  if output=$(bazel_in "$scratch" "${@:2}" 2>&1); then
    echo "$output" >&2
    fail "bazel ${*:2} took a dependency that deps.lock does not record"
  fi
  grep -qE "$pattern" <<< "$output" || { echo "$output" >&2; fail "bazel ${*:2} failed, but not as it has to"; }
  echo "refused, as it has to be: $(grep -m1 -E "$pattern" <<< "$output")"
}

unrecorded='not recorded in deps\.lock'
locked='not permitted with --lockfile_mode=error'


echo "the unedited workspace resolves and fetches"
copy
bazel_in "$scratch" build --nobuild //crates/wire

echo "an http_archive that deps.lock does not record"
copy
cat >> "$scratch/MODULE.bazel" << 'EOF'

http_archive = use_repo_rule("@bazel_tools//tools/build_defs/repo:http.bzl", "http_archive")

http_archive(
    name = "unrecorded",
    build_file_content = 'filegroup(name = "all", srcs = glob(["**"]), visibility = ["//visibility:public"])',
    sha256 = "9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23",
    strip_prefix = "zlib-1.3.1",
    urls = ["https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz"],
)
EOF
bazel_in "$scratch" mod deps --lockfile_mode=update > /dev/null
refused "$unrecorded" build --nobuild @unrecorded//:all

echo "a bazel_dep that the locked module graph lacks"
copy
echo 'bazel_dep(name = "rules_go", version = "0.59.0")' >> "$scratch/MODULE.bazel"
refused "$locked" build --nobuild //crates/wire
refused "$unrecorded" mod deps --lockfile_mode=update
