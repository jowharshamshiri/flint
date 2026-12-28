#!/bin/bash
# Has rack build and prove flint's programs, the supervisor and the worker, and puts them where flint's Bazel takes them for the runtime
# (bazel/programs.bzl): .flint/programs. rack proves only what has changed since its last build.
#
#   scripts/programs.sh
#   scripts/programs.sh --sources    prints the digest of the sources that the programs are made of, and builds nothing
set -euo pipefail
source "$(dirname "$0")/lib.sh"
cd "$FLINT_ROOT"

# The lock, which names the toolchain and the cans, and the code, specs and proofs of every member of the workspace.
sources() {
  local members
  mapfile -t members < <(sed -En 's/^    "([^"]+)",$/\1/p' rack-workspace.toml)
  [ ${#members[@]} -gt 0 ] || fail "rack-workspace.toml lists no member"
  {
    printf '%s\0' rack.lock
    find "${members[@]/%//rack.toml}" -print0
    for member in "${members[@]}"; do
      for part in src specs proofs lemmas; do [ ! -d "$member/$part" ] || find "$member/$part" -type f -print0; done
    done
  } | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d ' ' -f 1
}

case "$*" in
  --sources) sources; exit ;;
  '') ;;
  *) fail "usage: scripts/programs.sh [--sources]" ;;
esac

need_rack
programs=$FLINT_ROOT/.flint/programs
before=$(sources)
rm -rf "$programs"
mkdir -p "$programs"
for name in supervisor worker; do
  rack build --member "$name"
  install -m 755 "$(rack path --member "$name")" "$programs/$name"
done
[ "$(sources)" = "$before" ] || fail "the crates changed while rack built the programs: run it again"
echo "$before" > "$programs/sources"
echo "flint's programs, built and proved by rack: $programs"
