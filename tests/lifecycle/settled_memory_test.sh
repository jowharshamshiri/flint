#!/bin/bash
# The launcher takes what a session's processes may have together once, within its bounds, and before it has started any child
# (docs/specification.md §8.1, limits.memoryMiB; docs/interfaces.md, "The session's memory"). At any other time, and for a frame that is not
# exactly that, the supervisor has broken the protocol: the session ends with 4. The runtime's supervisor (tests/children/asking.c) sends
# what it is given.
#
#   settled_memory_test.sh RUNTIME_FLINT
set -uo pipefail
flint=$1
errors=$(mktemp "${TEST_TMPDIR:-/tmp}/errors.XXXXXX")
network='{"op":"spawn","role":"network"}'
ended='{"op":"terminate"}'

memory() { printf '{"op":"memory","mib":%s}' "$1"; }

# taken NAME PAYLOAD...: the launcher does all of them.
taken() {
  local name=$1 out status
  shift
  out=$(timeout 20 "$flint" "$@" 2> "$errors")
  status=$?
  [ "$status" = 0 ] && [ "$out" = "$(for _ in "$@"; do echo "done"; done)" ] || { echo "FAIL $name: status $status, $out: $(cat "$errors")"; exit 1; }
  echo "PASS $name"
}

# broken NAME PAYLOAD...: the launcher does all but the last, which ends the session.
broken() {
  local name=$1 out status
  shift
  out=$(timeout 20 "$flint" "$@" 2> "$errors")
  status=$?
  [ "$status" = 4 ] && [ "$out" = "$(for _ in "${@:2}"; do echo "done"; done)" ] && grep -q '"code":"FATAL","message":"launcher: the supervisor broke the control protocol' "$errors" ||
    { echo "FAIL $name: status $status, $out: $(cat "$errors")"; exit 1; }
  echo "PASS $name"
}

taken least "$(memory 512)" "$network"
taken most "$(memory 2048)" "$network"
taken unsaid "$network"
broken below "$(memory 511)"
broken over "$(memory 2049)"
broken none "$(memory 0)"
broken large "$(memory 18446744073709551615)"
broken past_counting "$(memory 18446744073709552128)"
broken twice "$(memory 1024)" "$(memory 1024)"
broken after_a_child "$network" "$(memory 1024)"
broken after_a_child_that_ended "$network" "$ended" "$(memory 1024)"
broken text "$(memory '"1024"')"
broken fraction "$(memory 1024.0)"
broken leading_zero "$(memory 0600)"
broken negative "$(memory -512)"
broken cut_short '{"op":"memory","mib":1024'
broken without_a_number '{"op":"memory"}'
broken more_members '{"op":"memory","mib":1024,"page":0}'
