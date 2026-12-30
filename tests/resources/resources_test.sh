#!/bin/bash
# Each file of resources/ is byte for byte the one of deps.lock's release that it is a copy of (resources/files.bzl).
#
#   resources_test.sh [FILE RELEASED]...
set -euo pipefail
fail() { echo "FAIL: $*" >&2; exit 1; }

# differing [FILE RELEASED]...: names each FILE that is not what was released.
differing() {
  while [ $# -gt 0 ]; do
    cmp -s "$1" "$2" || echo "$1"
    shift 2
  done
}

[ $# = 28 ] || fail "the test has $(($# / 2)) files, and resources/ has 14"
different=$(differing "$@")
[ -z "$different" ] || fail "not what deps.lock's release has:
$different"
echo "PASS released"

# One byte is enough to be refused.
changed=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}/changed
cp -L "$1" "$changed"
chmod u+w "$changed"
byte=$(od -An -tu1 -j 1000 -N 1 "$changed")
printf "\\x$(printf '%x' $(((byte + 1) % 256)))" | dd of="$changed" bs=1 seek=1000 conv=notrunc status=none
[ "$(differing "$changed" "$2")" = "$changed" ] || fail "a changed byte is not seen"
echo "PASS changed_byte"
