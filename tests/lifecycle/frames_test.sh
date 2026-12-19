#!/bin/bash
# T06 (docs/specification.md §8.3): a worker whose frame has an unexpected kind, sequence, id, length or generation
# is ended, and the supervisor goes on with the session Failed. Each runtime given has, as its worker, a child
# that answers the startup viewport command and breaks the protocol in one way when it gets the next one.
#
#   frames_test.sh CASE=RUNTIME_FLINT...
source "$(dirname "$0")/harness.sh"
plain_config "$work/flint.json"

declare -A says=(
  [kind]="a frame's kind is not one that the child may send"
  [sequence]="a chunk's sequence is not the next of its stream"
  [id]="a frame's id is not that of an outstanding request"
  [length]="a frame's length was 0 or more than 16 MiB"
  [generation]="a frame's generation is not the child's"
)

for argument; do
  name=${argument%%=*}
  start_ready "$(runtime "${argument#*=}")" "$work/flint.json"
  worker=$(worker_of "$LAUNCHER_PID")
  [ -n "$worker" ] || fail "$name: no worker is running"
  send '{"id":"1","method":"viewport","params":{"width":800,"height":600}}'
  receive
  [ "$REPLY" = '{"id":"1","ok":false,"error":{"code":"PROCESS_CRASH","message":"the page worker broke the internal protocol and was ended"}}' ] ||
    fail "$name: the command was answered $REPLY"
  gone_within 2 "$worker" || fail "$name: the worker $worker was not ended"
  grep -qxF "{\"level\":\"error\",\"code\":\"CHILD_TERMINATED\",\"message\":\"the page worker was ended: ${says[$name]}\"}" "$STDERR_FILE" ||
    fail "$name: no diagnostic for the violation"
  send '{"id":"2","method":"info","params":{}}'
  receive
  [[ $REPLY == *'"state":"Failed"'* ]] || fail "$name: the session is not Failed: $REPLY"
  send '{"id":"3","method":"close","params":{}}'
  receive
  finish
  [ "$STATUS" = 0 ] || fail "$name: flint exited with $STATUS"
  echo "PASS $name"
done
