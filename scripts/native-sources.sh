#!/bin/bash
# Writes crates/flint/native/sources.txt, what a build of the native programs downloads, as deps.lock has it: the package crates/flint has no deps.lock
# where rack builds it. brotli and woff2, which publish no archives, are not in the list but in the package, in native/sources (scripts/source-tars.sh).
#
#   scripts/native-sources.sh
#   scripts/native-sources.sh --check    fails if the file is not what it would write
set -euo pipefail
source "$(dirname "$0")/lib.sh"
case "$*" in '' | --check) ;; *) fail "usage: scripts/native-sources.sh [--check]" ;; esac
need jq
validate_lock
file=crates/flint/native/sources.txt
cd "$FLINT_ROOT"
written=$(
  echo "# What a build of the native programs downloads: name, SHA-256 and address. scripts/native-sources.sh writes it from deps.lock."
  jq -r '
    .entries[] | select(.name == "c-toolchain" or (.kind == "library" and .repository == null and .name != "glibc"))
    | "\(.name) \(.sha256) \(.url)"' "$DEPS_LOCK"
)
if [ "$*" = --check ]; then
  [ "$written" = "$(cat "$file")" ] || fail "$file is not what deps.lock gives: run scripts/native-sources.sh"
else
  echo "$written" > "$file"
fi
echo "$file: $(grep -vc '^#' <<< "$written") downloads for the native programs"
