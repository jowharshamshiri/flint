#!/bin/bash
# The harness of the compatibility probes: check.sh PROBE PROGRAM [LAUNCHER]. It runs the probe's program (under the
# launcher, for isolated_child), reads the frame that it answers with, and checks what the probe reports.
set -euo pipefail

# The paths are made whole, since run() starts the program from the test's scratch folder.
probe=$1 program=$(realpath "$2") launcher=${3:+$(realpath "$3")}
work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}
fail() { echo "FAIL $probe: $*" >&2; exit 1; }

# frame FILE: the body of the one frame in FILE, after checking that its header gives the body's length.
frame() {
  local size length
  size=$(stat -c %s "$1")
  [ "$size" -ge 4 ] || fail "the answer has no frame header ($size bytes)"
  length=$(od -An -tu1 -N4 "$1" | awk '{ print $1 * 16777216 + $2 * 65536 + $3 * 256 + $4 }')
  [ "$((size - 4))" = "$length" ] || fail "the header says $length bytes, but $((size - 4)) follow"
  tail -c +5 "$1"
}

# field NAME: a field of the answer's JSON object, as text.
field() {
  sed -En "s/.*\"$1\":(\"[^\"]*\"|-?[0-9]+|true|false).*/\1/p" <<< "$answer" | tr -d '"'
}

run() {
  local status=0
  (cd "$work" && "$@" < /dev/null | cat > "$work/answer") || status=$?
  [ "$status" = 0 ] || fail "the program exited with status $status"
  answer=$(frame "$work/answer")
  echo "$probe: $answer"
  [ "$(field probe)" = "$probe" ] || fail "the answer is not this probe's"
}

case "$probe" in
  isolated_child)
    [ -n "$launcher" ] || fail "isolated_child runs under the launcher"
    run "$launcher" "$program"
    [ "$(field pid)" = 1 ] || fail "its process id is $(field pid), not 1: it has no PID namespace of its own"
    [ "$(field uid)" = 0 ] || fail "its user id is $(field uid), not 0: it has no user namespace of its own"
    [ "$(field no_new_privs)" = 1 ] || fail "no_new_privs is not set"
    [ "$(field socket)" = -1 ] || fail "socket answered $(field socket), not -1 (EPERM): the seccomp filter let it through"
    ;;
  framed_io)
    # Frames of 0 bytes, 1 byte and 1 MiB come back unchanged.
    { printf '\0\0\0\0'; printf '\0\0\0\1x'; printf '\0\x10\0\0'; head -c 1048576 /dev/zero | tr '\0' 'a'; } > "$work/frames"
    "$program" < "$work/frames" > "$work/echo" || fail "the program exited with status $?"
    cmp "$work/frames" "$work/echo" || fail "the echoed frames differ from those sent"
    # A length of 16 MiB + 1 is refused with status 2, and nothing is echoed.
    status=0
    printf '\1\0\0\1' | "$program" > "$work/refused" || status=$?
    [ "$status" = 2 ] || fail "an oversized frame ended it with status $status, not 2"
    [ ! -s "$work/refused" ] || fail "it echoed something of an oversized frame"
    # Input that ends inside a frame ends it with status 3.
    status=0
    printf '\0\0\0\5ab' | "$program" > /dev/null || status=$?
    [ "$status" = 3 ] || fail "a frame cut short ended it with status $status, not 3"
    echo "framed_io: 3 frames echoed; an oversized frame refused; a cut frame detected"
    ;;
  monotonic_clock)
    run "$program"
    [ $(($(field second_ns) - $(field first_ns))) -ge "$(field slept_ns)" ] || fail "the clock moved less than the sleep"
    ;;
  entropy)
    run "$program"
    [ "${#answer}" -gt 0 ] && [ "$(field first | wc -c)" = 65 ] && [ "$(field second | wc -c)" = 65 ] ||
      fail "a block is not 32 bytes"
    [ "$(field first)" != "$(field second)" ] || fail "the two blocks are equal"
    ;;
  memory_accounting)
    run "$program"
    [ $(($(field peak_after_kib) - $(field peak_before_kib))) -ge 61440 ] || fail "the peak grew by less than 60 MiB"
    ;;
  file_io)
    run "$program"
    [ "$(field written)" = 1048576 ] && [ "$(field read)" = 1048576 ] && [ "$(field same)" = true ] ||
      fail "the file did not read back as it was written"
    [ ! -e "$work/file_io_probe.bin" ] || fail "the file was not removed"
    ;;
  *) fail "no such probe" ;;
esac
echo "PASS $probe"
