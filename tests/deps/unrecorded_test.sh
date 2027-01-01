#!/bin/bash
# Shows that flint's build refuses a dependency that deps.lock does not record.
#
#   tests/deps/unrecorded_test.sh
#
# It edits a scratch copy of flint's Bazel workspace, with this machine's settings, in three ways, and expects each
# to be refused:
#   - an http_archive of a real, intact archive that deps.lock does not record, with Bazel's lock file updated as a
#     developer would: the build may not download it;
#   - an http_file whose file the machine has, since another checkout's deps.lock records it: the build may not take it;
#   - a bazel_dep on a module that the locked graph lacks: the build refuses a lock file that would change, and
#     updating the lock file may not download the module's registry files.
# The unedited copy has to resolve and fetch first, so that a refusal is the edit's doing. The builds stop after
# fetching and analysis (--nobuild): that is where a dependency is taken. Run scripts/bootstrap.sh first.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
[ -x "$TOOLS/bazel" ] && [ -f "$FLINT_ROOT/.flint/bazelrc" ] || fail "run scripts/bootstrap.sh first"

scratch=$(mktemp -d "$FLINT_CACHE/unrecorded.XXXXXX")
workspace=$scratch/workspace
output_base=$scratch/output
mkdir "$workspace"

# scratch_bazel ARGS...: Bazel in the scratch workspace, with an output base below the scratch folder. The checkout's
# settings may name one that other builds share; the command line's wins over them.
scratch_bazel() {
  bazel_in "$workspace" --output_base="$output_base" "$@"
}

# Deletes the scratch folder, with the output base in it, and nothing else.
cleanup() {
  [ ! -f "$workspace/MODULE.bazel" ] || scratch_bazel shutdown 2> /dev/null || true
  rm -rf "$scratch"
}
trap cleanup EXIT

# A workspace like flint's, with its module, both lock files, settings and toolchain, its crates, what their BUILD files name in
# tests/support, and the probes, one of whose crates is a module of its own.
copy() {
  rm -rf "$workspace"/{*,.[!.]*}
  cp -r "$FLINT_ROOT"/{MODULE.bazel,MODULE.bazel.lock,deps.lock,REPO.bazel,.bazelrc,.bazelversion,BUILD.bazel,bazel,.flint,crates} "$workspace"
  mkdir "$workspace/tests"
  cp -r "$FLINT_ROOT"/tests/{support,probes} "$workspace/tests"
  ln -s "$FLINT_ROOT/toolchain" "$workspace/toolchain"
}

# refused PATTERN COMMAND...: the Bazel command has to fail, with a message that matches PATTERN.
refused() {
  local pattern=$1 output
  if output=$(scratch_bazel "${@:2}" 2>&1); then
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
used=$(scratch_bazel info output_base)
[ "$(realpath -m "$used")" = "$(realpath -m "$output_base")" ] ||
  fail "Bazel's output base is $used, not $output_base below the scratch folder: this test goes on with no other"
scratch_bazel build --nobuild @flint_wire//:flint_wire

echo "an http_archive that deps.lock does not record"
copy
cat >> "$workspace/MODULE.bazel" << 'EOF'

http_archive = use_repo_rule("@bazel_tools//tools/build_defs/repo:http.bzl", "http_archive")

http_archive(
    name = "unrecorded",
    build_file_content = 'filegroup(name = "all", srcs = glob(["**"]), visibility = ["//visibility:public"])',
    sha256 = "9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23",
    strip_prefix = "zlib-1.3.1",
    urls = ["https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz"],
)
EOF
scratch_bazel mod deps --lockfile_mode=update > /dev/null
refused "$unrecorded" build --nobuild @unrecorded//:all

echo "a file that another checkout recorded, and that the machine has for it"
copy
FILE_STORE=$scratch/files
cp -a "$REPOSITORY_CACHE" "$FILE_STORE"
echo "another checkout's" > "$scratch/other"
other=$(sha256sum "$scratch/other" | cut -d' ' -f1)
mkdir "$FILE_STORE/content_addressable/sha256/$other"
mv "$scratch/other" "$(stored "$other")"
REPOSITORY_CACHE=$scratch/repository
link_recorded
cat >> "$workspace/MODULE.bazel" << EOF

http_file = use_repo_rule("@bazel_tools//tools/build_defs/repo:http.bzl", "http_file")

http_file(name = "other", sha256 = "$other", urls = ["https://example.org/other"])
EOF
echo "common --repository_cache=$REPOSITORY_CACHE" >> "$workspace/.flint/bazelrc"
scratch_bazel mod deps --lockfile_mode=update > /dev/null
refused "$unrecorded" build --nobuild @other//file
# The machine's files themselves would have given it, so it is the checkout's own cache that refuses.
scratch_bazel build --nobuild --repository_cache="$FILE_STORE" @other//file

echo "a bazel_dep that the locked module graph lacks"
copy
echo 'bazel_dep(name = "rules_go", version = "0.59.0")' >> "$workspace/MODULE.bazel"
refused "$locked" build --nobuild @flint_wire//:flint_wire
refused "$unrecorded" mod deps --lockfile_mode=update
