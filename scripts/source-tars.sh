#!/bin/bash
# Makes the source archives of brotli and woff2, which publish none: a tar of each one's Git tree that deps.lock names, byte for byte the file
# that deps.lock records. docs/release.md says what for.
#
#   scripts/source-tars.sh [OUT]
#
# OUT is a folder, dist/ by default, which gets brotli-VERSION.tar and woff2-VERSION.tar. They are made anew from their repositories, and
# not taken from FLINT_CACHE.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
[ $# -le 1 ] || fail "usage: scripts/source-tars.sh [OUT]"
out=$(realpath -m "${1:-$FLINT_ROOT/dist}")
need git jq sha256sum
validate_lock
git_is_recent || use_built_git
mkdir -p "$out" "$FLINT_CACHE/downloads"
for name in brotli woff2; do
  entry=".entries[] | select(.name == \"$name\")"
  tar=$out/$name-$(lock "$entry | .version").tar
  make_snapshot "$name" "$(lock "$entry | .repository")" "$(lock "$entry | .commit")" "$(lock "$entry | .tree")" "$(lock "$entry | .sha256")" "$tar"
  chmod 644 "$tar"
  echo "$(lock "$entry | .sha256")  $tar"
done
