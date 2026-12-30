#!/bin/bash
# Writes crates/flint/native/sources.txt, what the native programs are built from, as deps.lock has it: the package crates/flint has no deps.lock
# where rack builds it. brotli and woff2, which publish no archives, are files of flint's release (docs/release.md).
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
  echo "# What the native programs are built from: name, SHA-256 and address. scripts/native-sources.sh writes it from deps.lock."
  jq -r --arg release "https://github.com/jowharshamshiri/flint/releases/download/v$(release_version)" '
    .entries[] | select(.name == "c-toolchain" or (.kind == "library" and .name != "glibc"))
    | "\(.name) \(.sha256) \(if .repository == null then .url else "\($release)/\(.name)-\(.version).tar" end)"' "$DEPS_LOCK"
)
if [ "$*" = --check ]; then
  [ "$written" = "$(cat "$file")" ] || fail "$file is not what deps.lock and bazel/release.bzl give: run scripts/native-sources.sh"
else
  echo "$written" > "$file"
fi
echo "$file: $(grep -vc '^#' <<< "$written") sources of the native programs"
