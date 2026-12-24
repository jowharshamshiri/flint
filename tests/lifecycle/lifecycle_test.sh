#!/bin/bash
# Process lifecycle (docs/specification.md §8.1, §11 N08, F16): the end of input and close exit 0 and end every
# child; a process that is stopped goes on when it is continued; SIGTERM ends every child and flint within 2 s;
# SIGKILL of flint leaves no child behind; a supervisor that is killed ends the run with status 4 and no child left.
#
#   lifecycle_test.sh RUNTIME_FLINT
source "$(dirname "$0")/harness.sh"
rt=$(runtime "$1")
plain_config "$work/flint.json"

# Starts flint and records its children: the supervisor, the network helper and the page worker.
begin() {
  start_ready "$rt" "$work/flint.json"
  kids=$(children "$LAUNCHER_PID")
  [ "$(wc -w <<< "$kids")" = 3 ] || fail "$1: flint has children \"$kids\", not a supervisor, a network helper and a worker"
}

begin end_of_input
finish
[ "$STATUS" = 0 ] || fail "end_of_input: exited with $STATUS"
gone $kids || fail "end_of_input: children outlived flint"
echo "PASS end_of_input"

# As a shell's job control does, or a host that is suspended: each process waits on where it was.
begin stopped
for pid in "$LAUNCHER_PID" $kids; do
  name=$(cat "/proc/$pid/comm")
  kill -STOP "$pid"
  sleep 0.1
  kill -CONT "$pid"
  sleep 0.2
  ! gone "$pid" || fail "stopped: $name ended after it was stopped and continued"
done
send '{"id":"1","method":"info","params":{}}'
receive
[[ $REPLY == '{"id":"1","ok":true,'* ]] || fail "stopped: flint answers $REPLY"
[ "$(children "$LAUNCHER_PID")" = "$kids" ] || fail "stopped: flint has other children than before"
finish
[ "$STATUS" = 0 ] || fail "stopped: exited with $STATUS"
echo "PASS stopped"

begin sigterm
started=$(date +%s%N)
kill -TERM "$LAUNCHER_PID"
gone_within 2 "$LAUNCHER_PID" $kids || fail "sigterm: flint or a child was still running 2 s after SIGTERM"
elapsed=$((($(date +%s%N) - started) / 1000000))
STATUS=0
wait "$LAUNCHER_PID" || STATUS=$?
[ "$STATUS" = 143 ] || fail "sigterm: exited with $STATUS, not 143"
echo "PASS sigterm (${elapsed} ms)"

begin sigkill_flint
kill -KILL "$LAUNCHER_PID"
gone_within 2 $kids || fail "sigkill_flint: children outlived flint: $kids"
wait "$LAUNCHER_PID" || true
echo "PASS sigkill_flint"

begin sigkill_supervisor
supervisor=$(supervisor_of "$LAUNCHER_PID")
[ -n "$supervisor" ] || fail "sigkill_supervisor: no supervisor among $kids"
kill -KILL "$supervisor"
gone_within 2 "$LAUNCHER_PID" $kids || fail "sigkill_supervisor: flint or a child outlived the supervisor"
STATUS=0
wait "$LAUNCHER_PID" || STATUS=$?
[ "$STATUS" = 4 ] || fail "sigkill_supervisor: exited with $STATUS, not 4"
grep -q '"code":"FATAL"' "$STDERR_FILE" || fail "sigkill_supervisor: no FATAL diagnostic"
echo "PASS sigkill_supervisor"
