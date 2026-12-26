#!/bin/bash
# Shows that checkouts of flint that share a FLINT_CACHE keep each other's files, and that each one's builds are given its own alone.
#
#   tests/deps/shared_files_test.sh
#
# Two scratch checkouts, `one` and `two`, have a deps.lock each, with files of their own and one that both record. Each acquires its files with
# scripts/lib.sh, as scripts/bootstrap.sh does, into one scratch FLINT_CACHE, which also has a file that neither records. The files are there
# before, so nothing is downloaded. tests/deps/unrecorded_test.sh shows what a build does with a file that its checkout does not have.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
need jq sha256sum

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export FLINT_CACHE=$scratch/cache

# file NAME: puts a file into the scratch cache, and prints its SHA-256.
file() {
  local sha256
  sha256=$(echo "the file $1" | sha256sum | cut -d' ' -f1)
  mkdir -p "$FLINT_CACHE/repository/content_addressable/sha256/$sha256"
  echo "the file $1" > "$FLINT_CACHE/repository/content_addressable/sha256/$sha256/file"
  echo "$sha256"
}

# records CHECKOUT SHA256...: gives the checkout a deps.lock that records these files.
records() {
  mkdir -p "$scratch/$1/scripts"
  cp "$FLINT_ROOT/scripts/lib.sh" "$scratch/$1/scripts/"
  jq -n '{entries: [{name: "rattle", kind: "toolchain", sha256: "not a file"}, ($ARGS.positional[]
    | {name: ., kind: "data", url: "https://example.org/\(.)", sha256: .})]}' --args "${@:2}" > "$scratch/$1/deps.lock"
}

# acquires CHECKOUT: what scripts/bootstrap.sh does for its files.
acquires() {
  (source "$scratch/$1/scripts/lib.sh" && acquire_all)
}

# has WHAT FOLDER SHA256...: the repository cache FOLDER has these files, each whole, and no other.
has() {
  local files=$2/content_addressable/sha256 sha256 want got
  want=$(printf '%s\n' "${@:3}" | sort)
  got=$(ls "$files" | sort)
  [ "$got" = "$want" ] || fail "$1 has the files
$got
but it has to have
$want"
  for sha256 in "${@:3}"; do
    echo "$sha256  $files/$sha256/file" | sha256sum --check --status || fail "$1's file $sha256 cannot be read, or is another"
  done
}

first=$(file first) second=$(file second) both=$(file both) neither=$(file neither)
all=("$first" "$second" "$both" "$neither")
records one "$first" "$both"
records two "$second" "$both"

acquires one
has "the shared cache, after one," "$FLINT_CACHE/repository" "${all[@]}"
has "one" "$scratch/one/.flint/repository" "$first" "$both"

acquires two
has "the shared cache, after two," "$FLINT_CACHE/repository" "${all[@]}"
has "two" "$scratch/two/.flint/repository" "$second" "$both"
has "one, after two," "$scratch/one/.flint/repository" "$first" "$both"

# A checkout that records a file no more has it no more, and the others keep it.
records one "$first"
acquires one
has "one, with less recorded," "$scratch/one/.flint/repository" "$first"
has "the shared cache, after one has less," "$FLINT_CACHE/repository" "${all[@]}"
has "two, after one has less," "$scratch/two/.flint/repository" "$second" "$both"

echo "checkouts that share a cache keep each other's files, and each has its own alone"
