#!/bin/bash
# A worker waits for a supervisor that attaches late (docs/specification.md §8.3; the launcher boundary): the
# launcher holds a writer of the worker's input FIFO until the supervisor has opened its own, so the worker's first
# read waits rather than seeing the end of its input. The runtime's supervisor (tests/children/late_attach.c)
# opens the FIFOs half a second after the worker starts, then expects its viewport command answered.
#
#   late_attach_test.sh RUNTIME_FLINT
set -uo pipefail
errors=$(mktemp "${TEST_TMPDIR:-/tmp}/errors.XXXXXX")
out=$(timeout 20 "$1" 2> "$errors")
status=$?
[ "$out" = '{"lateAttach":"answered"}' ] || { echo "FAIL: the late supervisor got $out (status $status): $(cat "$errors")"; exit 1; }
[ "$status" = 0 ] || { echo "FAIL: flint exited with $status"; exit 1; }
echo "PASS late_attach"
