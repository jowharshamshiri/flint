#!/bin/bash
# Makes flint's release in dist/ (docs/specification.md §13), from a checkout without uncommitted changes:
#
#   scripts/package.sh
#
#   flint-VERSION-linux-x86_64.tar.zst           the runtime with its documents, schemas, example, licences, SBOM and manifest
#   flint-VERSION-linux-x86_64.manifest.json     that manifest: each file's SHA-256, the commit, the build and the toolchain
#   flint-VERSION-relink-linux-x86_64.tar.zst    what glibc's and FriBidi's licence asks for: package/relink.md
#   *.tar.zst.sha256                             each archive's digest
#
# One commit gives the same bytes wherever it is built. Nothing is signed here: docs/release.md says how the maintainer signs.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
[ $# = 0 ] || fail "usage: scripts/package.sh"
need sha256sum
ready_to_build
unchanged
"$FLINT_ROOT/scripts/programs.sh"
stem=flint-$(release_version)
files=("$stem-linux-x86_64.tar.zst" "$stem-linux-x86_64.manifest.json" "$stem-relink-linux-x86_64.tar.zst")
bazel_in "$FLINT_ROOT" build --workspace_status_command="$FLINT_ROOT/scripts/status.sh" //package

# A signature or digest of an earlier build of this release would be of other bytes.
mkdir -p "$FLINT_ROOT/dist"
cd "$FLINT_ROOT/dist"
rm -f -- "$stem"-*
for file in "${files[@]}"; do
  install -m 644 "$FLINT_ROOT/bazel-bin/package/package/$file" "$file"
  [[ $file != *.tar.zst ]] || sha256sum "$file" > "$file.sha256"
done
ls -l "$stem"-*
