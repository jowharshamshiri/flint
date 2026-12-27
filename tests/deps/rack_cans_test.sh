#!/bin/bash
# Shows how scripts/lib.sh gives rack.lock's cans to flint's Bazel, and what it refuses of them.
#
#   tests/deps/rack_cans_test.sh
#
# Two scratch checkouts, `one` and `two`, share a FLINT_CACHE and rack's archives, which the registry that `rack fetch` writes in each names. Each locks a can `shared` in a version of
# its own, and `one` a can `own`. It builds nothing and downloads nothing.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
need jq sha256sum tar

scratch=$(mktemp -d)
trap 'chmod -R u+w "$scratch"; rm -rf "$scratch"' EXIT
export FLINT_CACHE=$scratch/cache
archives=$scratch/archives
mkdir -p "$archives"

# archive NAME VERSION: puts the archive of a can into rack's folder, and prints its SHA-256.
archive() {
  local folder=$scratch/source/$1-$2 sha256
  mkdir -p "$folder"
  echo "$1 $2" > "$folder/rack.toml"
  tar -czf "$scratch/archive" -C "$scratch/source" "$1-$2"
  sha256=$(sha256sum "$scratch/archive" | cut -d' ' -f1)
  mv "$scratch/archive" "$archives/$sha256"
  echo "$sha256"
}

# locks CHECKOUT NAME=VERSION=SHA256...: gives the checkout a rack.lock and rack's registry of these cans, and a deps.lock of none.
locks() {
  local can name version sha256
  mkdir -p "$scratch/$1/scripts"
  cp "$FLINT_ROOT/scripts/lib.sh" "$scratch/$1/scripts/"
  jq -n '{cans: [$ARGS.positional[] | split("=") | {name: .[0], version: .[1], archiveSha256: .[2]}]}' --args "${@:2}" > "$scratch/$1/rack.lock"
  echo '{"entries": [{"name": "zlib", "kind": "library"}]}' > "$scratch/$1/deps.lock"
  rm -rf "$scratch/$1/.rack"
  for can in "${@:2}"; do
    IFS='=' read -r name version sha256 <<< "$can"
    mkdir -p "$scratch/$1/.rack/registry/modules/can.$name/$version"
    jq -n --arg url "file://$archives/$sha256" '{type: "archive", url: $url}' > "$scratch/$1/.rack/registry/modules/can.$name/$version/source.json"
  done
}

# in_checkout CHECKOUT FUNCTION: runs a function of the checkout's lib.sh.
in_checkout() { (source "$scratch/$1/scripts/lib.sh" && "$2"); }

# As a script calls it that goes on after a failure, where Bash's -e does not hold.
check_or_go_on() { check_cans || true; }

# gives CHECKOUT NAME TEXT: the can that the checkout's Bazel takes has to be this one.
gives() {
  in_checkout "$1" check_cans
  [ "$(cat "$scratch/$1/.flint/cans/$2/rack.toml")" = "$3" ] || fail "$1 has $(cat "$scratch/$1/.flint/cans/$2/rack.toml") for $3"
}

# refused PATTERN CHECKOUT FUNCTION: the function has to fail, with a message that matches PATTERN.
refused() {
  local output
  ! output=$(in_checkout "$2" "$3" 2>&1) || fail "not refused, but it has to be: $1"
  grep -qE "$1" <<< "$output" || fail "refused, but not for this: $1: $output"
  echo "refused, as it has to be: $output"
}

old=$(archive shared 0.1.0) new=$(archive shared 0.2.0) own=$(archive own 0.1.0)

echo "two checkouts that share a cache, each with its own version of a can"
locks one "shared=0.1.0=$old" "own=0.1.0=$own"
locks two "shared=0.2.0=$new"
in_checkout one link_cans
in_checkout two link_cans
gives one shared "shared 0.1.0"
gives one own "own 0.1.0"
gives two shared "shared 0.2.0"
[ ! -e "$scratch/two/.flint/cans/own" ] || fail "two has a can that its rack.lock does not name"

echo "links that are not rack.lock's"
locks one "shared=0.2.0=$new" "own=0.1.0=$own"
refused "cans/shared is not the can shared of rack\.lock \($new\)" one check_cans
in_checkout one link_cans
gives one shared "shared 0.2.0"
gives two shared "shared 0.2.0"
rm "$scratch/one/.flint/cans/own"
refused "cans/own is not the can own of rack\.lock \($own\)" one check_cans

echo "a can that deps.lock lists too"
in_checkout one link_cans
jq '.entries += [{name: "own", kind: "can"}]' "$scratch/one/deps.lock" > "$scratch/edited"
mv "$scratch/edited" "$scratch/one/deps.lock"
refused "deps\.lock lists the can own, whose version rack\.lock says" one check_cans

echo "archives that are not what rack.lock says"
none=$(printf '0%.0s' {1..64})
cp "$archives/$own" "$archives/$none"
locks two "own=0.1.0=$none"
refused "the archive of the can own does not have rack\.lock's SHA-256" two link_cans
[ ! -e "$FLINT_CACHE/cans/$none" ] && [ -z "$(find "$FLINT_CACHE/cans" -name 'part.*')" ] || fail "a can with another SHA-256 was unpacked"
rm "$archives/$none"
refused "own/0\.1\.0/source\.json names no archive of the can own 0\.1\.0: run rack fetch" two link_cans
rm -r "$scratch/two/.rack"
refused "own/0\.1\.0/source\.json names no archive of the can own 0\.1\.0: run rack fetch" two link_cans

echo "a checkout without a rack.lock"
rm "$scratch/two/rack.lock"
refused "rack\.lock does not list its cans" two check_or_go_on

echo "flint's Bazel is given rack.lock's cans, and no others"
