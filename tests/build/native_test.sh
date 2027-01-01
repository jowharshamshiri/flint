#!/bin/bash
# The build refuses a native program that the pinned C toolchain (deps.lock: c-toolchain) did not build alone
# (crates/flint/native/build.sh check, with which every build of a program ends). It accepts flint's native programs,
# and refuses:
#   - a program that also holds an object of the host's compiler or C library: its .comment holds another GCC's record;
#   - a program that holds no object of the pinned toolchain;
#   - a dynamically linked program, which would run with the host's C library: deps.lock's Python is one.
#
#   native_test.sh BUILD_SH GCC LAUNCHER NETWORK CODEC PROBE_LAUNCHER CHILD PYTHON
set -euo pipefail
build=$1 bin=$(dirname "$2") launcher=$3 network=$4 codec=$5 probe_launcher=$6 child=$7 python=$8
toolchain=$(dirname "$bin") target=x86_64-buildroot-linux-gnu
objcopy=$bin/$target-objcopy
work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# refused NAME PROGRAM MESSAGE: the check refuses PROGRAM, saying MESSAGE.
refused() {
  local status=0 said
  said=$("$build" check "$toolchain" "$2" 2>&1) || status=$?
  [ "$status" = 1 ] || fail "$1: the check exited with $status: $said"
  [[ $said == *"$3"* ]] || fail "$1: the check said: $said"
  echo "PASS $1"
}

for program in "$launcher" "$network" "$codec" "$probe_launcher" "$child"; do
  "$build" check "$toolchain" "$program" || fail "accepted: the check refused $program"
done
echo "PASS accepted"

# The records GCC leaves in .comment: the pinned toolchain's, and the host's as Debian 13's GCC writes it.
"$bin/$target-readelf" --string-dump=.comment "$launcher" > "$work/records"
pinned=$(sed -En 's/^ *\[ *[0-9a-f]+\] +//p' "$work/records")
[[ $pinned == "GCC: (toolchains.bootlin.com 2026.08-1) 15.3.0" ]] || fail "the launcher records $pinned"
host='GCC: (Debian 14.2.0-19) 14.2.0'

# The launcher with an object of the host's compiler linked in: both records.
printf '%s\0%s\0' "$pinned" "$host" > "$work/both"
"$objcopy" --update-section .comment="$work/both" "$launcher" "$work/with_host_object"
refused with_host_object "$work/with_host_object" "holds code that another compiler or C library built, not the pinned toolchain ($pinned): $host"

# The launcher as the host's compiler alone would have built it.
printf '%s\0' "$host" > "$work/host"
"$objcopy" --update-section .comment="$work/host" "$launcher" "$work/host_built"
refused host_built "$work/host_built" "holds no code of the pinned toolchain ($pinned)"

refused dynamic "$(realpath "$python")" "is dynamically linked: it would run with the host's C library"
