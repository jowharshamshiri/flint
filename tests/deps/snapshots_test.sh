#!/bin/bash
# Shows what flint refuses of deps.lock's snapshots of Git repositories, by scripts/lib.sh.
#
#   tests/deps/snapshots_test.sh
#
# It makes two small Git repositories, `first` and `second`, and pins `first` in a scratch copy of deps.lock. As it is, it is taken; then one
# thing at a time is wrong, and each has to be refused for that reason:
#   - in the entry: no repository, another address than the repository's, no commit, no tree;
#   - on acquiring: a commit whose tree is another, a snapshot whose SHA-256 is another.
# The files go into a cache below the scratch folder, not into the machine's.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
need git jq sha256sum
git_is_recent || use_built_git

scratch=$(mktemp -d "${TMPDIR:-/tmp}/flint-snapshots.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
export FLINT_CACHE=$scratch/flint
FILE_STORE=$scratch/cache
cp "$DEPS_LOCK" "$scratch/deps.lock"
DEPS_LOCK=$scratch/deps.lock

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

# source_of NAME: a repository with one file.
source_of() {
  mkdir -p "$scratch/source/$1"
  git -C "$scratch/source/$1" init --quiet
  echo "$1" > "$scratch/source/$1/file"
}

# pin NAME: commits the repository's folder, and puts its snapshot into the cache and its entry into deps.lock.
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
    "https://example.org/\($name).git" as $url
    | .entries |= map(select(.name != $name)) + [{name: $name, kind: "test-suite", origin: "chosen", version: "0.1.0", url: $url,
        sha256: $sha256, license: "Apache-2.0", build_flags: [], role: "A test.", repository: $url, commit: $commit, tree: $tree}]'
}

# edit JQ...: changes the scratch deps.lock.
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

echo "a snapshot that is as deps.lock says"
source_of first
source_of second
pin first
pin second
validate_lock
[ "$(tar -xOf "$(stored "$(lock '.entries[] | select(.name == "first") | .sha256')")" first/file)" = first ] || fail "the snapshot of first does not hold its file"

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
