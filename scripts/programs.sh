#!/bin/bash
# Has rack build and prove flint's programs, and puts them where flint's Bazel takes them (bazel/programs.bzl): .flint/programs. They are the
# members of kind `bin`: the supervisor and the worker, for the runtime, and the compatibility probes, for their tests (docs/probes.md).
# rack proves only what has changed since its last build.
#
#   scripts/programs.sh
#   scripts/programs.sh --sources    prints the digest of the sources that the programs are made of, and builds nothing
set -euo pipefail
source "$(dirname "$0")/lib.sh"
cd "$FLINT_ROOT"

mapfile -t members < <(sed -En 's/^    "([^"]+)",$/\1/p' rack-workspace.toml)
[ ${#members[@]} -gt 0 ] || fail "rack-workspace.toml lists no member"

# The lock, which names the toolchain and the cans, and the code, specs and proofs of every member of the workspace.
sources() {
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
mapfile -t names < <(for member in "${members[@]}"; do
  ! grep -qx 'kind = "bin"' "$member/rack.toml" || sed -En 's/^name = "([^"]+)"$/\1/p' "$member/rack.toml"
done)
[ ${#names[@]} -gt 0 ] || fail "no member of rack-workspace.toml is a program"
programs=$FLINT_ROOT/.flint/programs
before=$(sources)
rm -rf "$programs"
mkdir -p "$programs"
for name in "${names[@]}"; do
  rack build --member "$name"
  install -m 755 "$(rack path --member "$name")" "$programs/$name"
done
[ "$(sources)" = "$before" ] || fail "the crates changed while rack built the programs: run it again"
echo "$before" > "$programs/sources"
echo "flint's programs, built and proved by rack: $programs"
