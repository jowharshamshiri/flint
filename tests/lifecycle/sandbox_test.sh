#!/bin/bash
# Isolation (docs/specification.md §12 S01, §8.1 --self-test, §13): `flint --self-test` passes, and fails closed
# with status 3 when namespaces or seccomp are denied; a worker cannot open a socket, start or execute a program,
# open the host's files or map executable memory; the network helper reports its isolation, reading a link
# among what it is refused; and the codec helper reports its own, with no network and only the bundled fonts.
#
#   sandbox_test.sh RUNTIME_FLINT ESCAPE_RUNTIME_FLINT ESCAPE DENY
source "$(dirname "$0")/harness.sh"
rt=$(runtime "$1")
escape_rt=$(runtime "$2")
escape=$3
deny=$4
plain_config "$work/flint.json"

out=$("$rt/flint" --self-test 2> "$STDERR_FILE") || fail "--self-test exited with $?: $out"
[[ $out == '{"selfTest":"passed","checks":{'*'}}' ]] || fail "--self-test printed $out"
[[ $out != *false* ]] || fail "--self-test passed with a failed check: $out"
for check in supervisor.socketRefused supervisor.writeRefused supervisor.noNewPrivs worker.started worker.answered \
  worker.pidNamespace worker.parentHidden worker.userNamespace worker.noNewPrivs worker.socketRefused \
  worker.openRefused worker.ended network.started network.answered network.pidNamespace network.parentHidden \
  network.userNamespace network.noNewPrivs network.hostFilesHidden network.execRefused network.bindRefused \
  network.readlinkRefused network.readlinkatRefused network.ended codec.started codec.answered codec.pidNamespace \
  codec.parentHidden codec.userNamespace codec.noNewPrivs codec.hostFilesHidden codec.writeRefused \
  codec.socketRefused codec.execRefused codec.fontsReadable codec.ended; do
  [[ $out == *"\"$check\":true"* ]] || fail "--self-test did not check $check: $out"
done
echo "PASS self_test"

for mechanism in namespaces seccomp; do
  status=0
  out=$("$deny" "$mechanism" "$rt/flint" --self-test 2> "$STDERR_FILE") || status=$?
  [ "$status" = 3 ] || fail "self_test_without_$mechanism: exited with $status, not 3"
  [ -z "$out" ] || fail "self_test_without_$mechanism: printed $out"
  grep -q '^{"level":"error","code":"SANDBOX","message":"launcher: [^"]*"}$' "$STDERR_FILE" ||
    fail "self_test_without_$mechanism: no SANDBOX diagnostic"
  echo "PASS self_test_without_$mechanism"
done

# The escape child, outside any sandbox, reports what it could do: the test can see an escape.
frame='{"v":1,"kind":"request","id":"1","generation":"0","payload":{"command":{"method":"viewport","params":{"width":1280,"height":720}}}}'
answer=$({ printf "\\x00\\x00\\x00\\x$(printf %02x ${#frame})"; printf '%s' "$frame"; } | timeout 5 "$escape" | head -c 300 | tail -c +5 || true)
[[ $answer == *'"message":"escaped: '* ]] || fail "escape_control: outside the sandbox it reported $answer"
echo "PASS escape_control"

# In the sandbox every attempt is refused, so it takes its surface and the session starts.
start_ready "$escape_rt" "$work/flint.json"
send '{"id":"1","method":"close","params":{}}'
receive
finish
[ "$STATUS" = 0 ] || fail "escape_refused: exited with $STATUS"
echo "PASS escape_refused"
