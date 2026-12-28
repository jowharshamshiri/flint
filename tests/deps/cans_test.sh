#!/bin/bash
# Shows what flint refuses of deps.lock's rattle cans, by scripts/lib.sh and bazel/locked.bzl.
#
#   tests/deps/cans_test.sh
#
# It makes two small cans in Git repositories of its own, `first` and `second`, which needs `first`, and pins them in the
# deps.lock of a scratch copy of flint's Bazel workspace. As they are, they are taken; then one thing at a time is wrong,
# and each has to be refused for that reason:
#   - in the entry: no repository, another address than the repository's, no commit, no tree;
#   - on acquiring: a commit whose tree is another, a snapshot whose SHA-256 is another;
#   - in the build: a rack.toml with another name or version, a can without its licence, a can that another needs and
#     that is not pinned, a snapshot that was not acquired.
# The files go into a cache below the scratch folder, not into the machine's. Run scripts/bootstrap.sh first.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
[ -x "$TOOLS/bazel" ] && [ -f "$FLINT_ROOT/.flint/bazelrc" ] || fail "run scripts/bootstrap.sh first"
git_is_recent || use_built_git

scratch=$(mktemp -d "$FLINT_CACHE/cans.XXXXXX")
workspace=$scratch/workspace
output_base=$scratch/output
mkdir "$workspace"

# The command line's output base wins over one that the checkout's settings name.
scratch_bazel() {
  bazel_in "$workspace" --output_base="$output_base" "$@"
}

# Deletes the scratch folder, with the output base in it, and nothing else.
cleanup() {
  [ ! -f "$workspace/MODULE.bazel" ] || scratch_bazel shutdown 2> /dev/null || true
  chmod -R u+w "$scratch"
  rm -rf "$scratch"
}
trap cleanup EXIT

# The checkout's links to its files, so that what is added here is added here alone. Bazel reads this folder itself.
cp -a "$REPOSITORY_CACHE" "$scratch/cache"
FILE_STORE=$scratch/cache
cp -r "$FLINT_ROOT"/{MODULE.bazel,MODULE.bazel.lock,deps.lock,REPO.bazel,.bazelrc,.bazelversion,BUILD.bazel,bazel,.flint,crates} "$workspace"
mkdir "$workspace/tests"
cp -r "$FLINT_ROOT/tests/support" "$workspace/tests"
ln -s "$FLINT_ROOT/toolchain" "$workspace/toolchain"
echo "common --repository_cache=$FILE_STORE" >> "$workspace/.flint/bazelrc"
echo 'use_repo(locked, "first", "second")' >> "$workspace/MODULE.bazel"
DEPS_LOCK=$workspace/deps.lock

# refused PATTERN COMMAND...: the command has to fail, with a message that matches PATTERN.
refused() {
  local pattern=$1 output
  if output=$("${@:2}" 2>&1); then
    echo "$output" >&2
    fail "not refused, but it has to be: $pattern"
  fi
  grep -qE "$pattern" <<< "$output" || { echo "$output" >&2; fail "refused, but not for this: $pattern"; }
  echo "refused, as it has to be: $(grep -m1 -E "$pattern" <<< "$output")"
}

# source_of NAME [OTHER]: a can's folder, whose crate is a list of its files and those of the can OTHER.
source_of() {
  local folder=$scratch/source/$1
  rm -rf "$folder"
  mkdir -p "$folder/src"
  git -C "$folder" init --quiet
  echo "//! $1" > "$folder/src/lib.rt"
  echo "The licence of $1." > "$folder/LICENSE"
  printf 'schema = 1\nname = "%s"\nversion = "0.1.0"\n' "$1" > "$folder/rack.toml"
  printf 'filegroup(name = "%s", srcs = ["src/lib.rt"%s], visibility = ["//visibility:public"])\n' "$1" "${2:+, \"@$2//:$2\"}" \
    > "$folder/BUILD.bazel"
}

# pin NAME: commits the can's folder, and puts its snapshot into the cache and its entry into deps.lock.
pin() {
  local folder=$scratch/source/$1 commit tree sha256
  git -C "$folder" add --all
  git -C "$folder" -c user.name=flint -c user.email=flint@example.org commit --quiet --message "$1"
  commit=$(git -C "$folder" rev-parse HEAD)
  tree=$(git -C "$folder" rev-parse 'HEAD^{tree}')
  mkdir -p "$FLINT_CACHE/downloads"
  snapshot "$1" "$folder" "$commit" "$tree" "$scratch/$1.tar"
  sha256=$(sha256sum "$scratch/$1.tar" | cut -d' ' -f1)
  acquire_snapshot "$1" "$folder" "$commit" "$tree" "$sha256"
  edit --arg name "$1" --arg commit "$commit" --arg tree "$tree" --arg sha256 "$sha256" '
    "https://cans.example.org/\($name).git" as $url
    | .entries |= map(select(.name != $name)) + [{name: $name, kind: "can", origin: "chosen", version: "0.1.0", url: $url,
        sha256: $sha256, license: "Apache-2.0", build_flags: [], role: "A test.", repository: $url, commit: $commit, tree: $tree}]'
}

# edit JQ...: changes the scratch workspace's deps.lock.
edit() {
  jq "$@" "$DEPS_LOCK" > "$scratch/edited.lock"
  mv "$scratch/edited.lock" "$DEPS_LOCK"
}

# with_first JQ PATTERN: with first's entry changed so, validate_lock has to refuse it.
with_first() {
  cp "$DEPS_LOCK" "$scratch/kept.lock"
  edit "(.entries[] | select(.name == \"first\")) |= ($1)"
  refused "$2" validate_lock_alone
  mv "$scratch/kept.lock" "$DEPS_LOCK"
}
validate_lock_alone() { (validate_lock); }
acquire_alone() { (acquire_snapshot "$@"); }
build() { scratch_bazel build --nobuild "$@"; }

echo "two cans that are as deps.lock says"
source_of first
source_of second first
pin first
pin second
validate_lock
build @first//:first @second//:second

echo "entries that are wrong"
with_first 'del(.repository)' '^first: repository must name the Git repository of a snapshot'
with_first '.url = "https://elsewhere.example.org/first.git"' '^first: url of a Git snapshot must be its repository'
with_first 'del(.commit)' "^first: tree of a Git snapshot must be its commit's full tree id"
with_first 'del(.tree)' "^first: tree of a Git snapshot must be its commit's full tree id"

echo "snapshots that are not what the entry says"
first=$scratch/source/first
commit=$(git -C "$first" rev-parse HEAD)
tree=$(git -C "$first" rev-parse 'HEAD^{tree}')
none=$(printf '0%.0s' {1..64})
refused "first's commit $commit does not have the tree" acquire_alone first "$first" "$commit" "$(git -C "$scratch/source/second" rev-parse 'HEAD^{tree}')" "$none"
refused 'the snapshot of first has SHA-256 [0-9a-f]{64}, but deps.lock records 0{64}' acquire_alone first "$first" "$commit" "$tree" "$none"
[ ! -e "$(stored "$none")" ] || fail "a snapshot with another SHA-256 is in the cache"

echo "cans that are not what the entry says"
sed -i 's/^version = .*/version = "0.1.1"/' "$first/rack.toml"
pin first
refused "can first 0\.1\.0: its rack\.toml does not say version = \"0\.1\.0\"" build @first//:first
source_of first
sed -i 's/^name = .*/name = "third"/' "$first/rack.toml"
pin first
refused "can first 0\.1\.0: its rack\.toml does not say name = \"first\"" build @first//:first
source_of first
rm "$first/LICENSE"
pin first
refused "can first has no LICENSE at the root of" build @first//:first

echo "a can that was not acquired"
edit --arg none "$none" '(.entries[] | select(.name == "first")).sha256 = $none'
refused 'not recorded in deps\.lock' build @first//:first

echo "a can that another needs, and that is not pinned"
sed -i 's/^use_repo(locked, "first", "second")$/use_repo(locked, "second")/' "$workspace/MODULE.bazel"
edit '.entries |= map(select(.name != "first"))'
refused "No repository visible as '@first'" build @second//:second
