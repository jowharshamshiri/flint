#!/bin/bash
# Verifies an archive of flint's runtime (docs/specification.md §13), without running anything of it:
#
#   FLINT_PUBLIC_KEY=PEM scripts/verify.sh ARCHIVE
#   scripts/verify.sh --unsigned ARCHIVE
#
# ARCHIVE is flint-VERSION-linux-x86_64.tar.zst, with ARCHIVE.sha256 and, signed, ARCHIVE.sig beside it. FLINT_PUBLIC_KEY names the
# maintainer's Ed25519 public key, which has to come by another way than the archive. --unsigned leaves the signature out, for an archive
# that you built yourself.
#
# It checks the signature of the digest, the digest of the archive, that the archive is one folder of plain files, that those are the files of
# its manifest, each with its size, mode and SHA-256, and the sizes that §11 allows (N01).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
usage="usage: FLINT_PUBLIC_KEY=PEM scripts/verify.sh ARCHIVE, or scripts/verify.sh --unsigned ARCHIVE"
signed=1
[ "${1:-}" != --unsigned ] || { signed=; shift; }
[ $# = 1 ] && [[ $1 != -* ]] || fail "$usage"
need sha256sum openssl tar zstd jq find stat

archive=$(realpath -e -- "$1") || fail "there is no $1"
name=$(basename "$archive")
[[ $name =~ ^flint-([0-9]+\.[0-9]+\.[0-9]+)-linux-x86_64\.tar\.zst$ ]] || fail "$name is not named flint-VERSION-linux-x86_64.tar.zst"
release=${BASH_REMATCH[1]} folder=${name%.tar.zst}
[ -f "$archive.sha256" ] || fail "there is no $name.sha256 beside the archive"

if [ -n "$signed" ]; then
  [ -n "${FLINT_PUBLIC_KEY:-}" ] || fail "FLINT_PUBLIC_KEY does not name the maintainer's public key; $usage"
  [ -f "$FLINT_PUBLIC_KEY" ] || fail "FLINT_PUBLIC_KEY: there is no $FLINT_PUBLIC_KEY"
  [ -f "$archive.sig" ] || fail "the archive is not signed: there is no $name.sig beside it"
  kind=$(openssl pkey -pubin -in "$FLINT_PUBLIC_KEY" -noout -text 2> /dev/null | sed -n 1p) || true
  [[ $kind == "ED25519 Public-Key:"* ]] || fail "FLINT_PUBLIC_KEY: $FLINT_PUBLIC_KEY is no Ed25519 public key"
  openssl pkeyutl -verify -pubin -inkey "$FLINT_PUBLIC_KEY" -rawin -in "$archive.sha256" -sigfile "$archive.sig" > /dev/null 2>&1 ||
    fail "$name.sig is not a signature of $name.sha256 by that key"
  echo "signature: good"
else
  echo "signature: not checked (--unsigned)"
fi

digest=$(sha256sum < "$archive" | cut -d ' ' -f 1)
[ "$(cat "$archive.sha256")" = "$digest  $name" ] || fail "$name has SHA-256 $digest, but $name.sha256 says: $(cat "$archive.sha256")"
echo "digest: $digest"

scratch=$(mktemp -d "${TMPDIR:-/tmp}/flint-verify.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
zstd --quiet --decompress --stdout "$archive" > "$scratch/tar" || fail "$name is not a whole zstd file"
# Only folders and plain files, all in the one folder, before anything is unpacked.
tar --list --verbose --quoting-style=escape --file "$scratch/tar" > "$scratch/listing" || fail "$name holds no whole tar"
! grep -vE '^[-d]' "$scratch/listing" >&2 || fail "$name holds what is neither a file nor a folder"
tar --list --quoting-style=escape --file "$scratch/tar" > "$scratch/names"
! grep -vE "^$folder/" "$scratch/names" >&2 || fail "$name holds what is outside its folder $folder"
! grep -E '(^|/)\.\.?(/|$)|\\' "$scratch/names" >&2 || fail "$name holds a name that is not plain"
[ -z "$(sort "$scratch/names" | uniq -d)" ] || fail "$name holds a file twice: $(sort "$scratch/names" | uniq -d | sed -n 1p)"
mkdir "$scratch/out"
tar --extract --same-permissions --no-same-owner --file "$scratch/tar" --directory "$scratch/out"

cd "$scratch/out/$folder"
jq -e --arg release "$release" '.name == "flint" and .release == $release and .platform == "linux-x86_64"
  and (.commit | test("^[0-9a-f]{40}$")) and (.files | length > 0)' manifest.json > /dev/null 2>&1 ||
  fail "$name's manifest.json is not the manifest of flint $release for linux-x86_64"
jq -r '.files[] | "\(.path)\t\(.mode)\t\(.size)\t\(.sha256)"' manifest.json | LC_ALL=C sort > "$scratch/told"
while IFS= read -r -d '' file; do
  [ "$file" != ./manifest.json ] || continue
  printf '%s\t0%s\t%s\n' "${file#./}" "$(stat --format=$'%a\t%s' "$file")" "$(sha256sum < "$file" | cut -d ' ' -f 1)"
done < <(find . -type f -print0) | LC_ALL=C sort > "$scratch/found"
difference=$(diff "$scratch/told" "$scratch/found") ||
  fail "the files are not those of the manifest (<), but (>), by path, mode, size and SHA-256:
$difference"
echo "files: $(wc -l < "$scratch/found"), each as the manifest has it"

compressed=$(stat --format=%s "$archive") extracted=$(find . -type f -printf '%s\n' | awk '{ sum += $1 } END { print sum }')
((compressed <= 60 * 1048576)) || fail "$name has $compressed bytes, over 60 MiB"
((extracted <= 160 * 1048576)) || fail "$name's files have $extracted bytes, over 160 MiB"
echo "sizes: $compressed bytes compressed, $extracted extracted"
echo "verified: flint $release, commit $(jq -r .commit manifest.json), build $(jq -r .build manifest.json)"
