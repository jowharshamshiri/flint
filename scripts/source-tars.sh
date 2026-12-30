#!/bin/bash
# Makes the source archives of brotli and woff2, which publish none: a tar of each one's Git tree that deps.lock names, byte for byte the file
# that deps.lock records. They are committed in crates/flint/native/sources, and made again when deps.lock names another version.
#
#   scripts/source-tars.sh
#
# They are made anew from their repositories, and not taken from FLINT_CACHE.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
[ $# = 0 ] || fail "usage: scripts/source-tars.sh"
need git jq sha256sum
validate_lock
git_is_recent || use_built_git
out=$FLINT_ROOT/crates/flint/native/sources
mkdir -p "$out" "$FLINT_CACHE/downloads"
for name in brotli woff2; do
  entry=".entries[] | select(.name == \"$name\")"
  make_snapshot "$name" "$(lock "$entry | .repository")" "$(lock "$entry | .commit")" "$(lock "$entry | .tree")" "$(lock "$entry | .sha256")" "$out/$name.tar"
  chmod 644 "$out/$name.tar"
  echo "$(lock "$entry | .sha256")  crates/flint/native/sources/$name.tar"
done
