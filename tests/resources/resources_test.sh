#!/bin/bash
# Each file of crates/flint/resources, and each archive of crates/flint/native/sources, is byte for byte what deps.lock names (tests/resources/BUILD.bazel).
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

[ $# = 56 ] || fail "the test has $(($# / 2)) files, and there are 26 of the runtime's data and 2 archives"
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
