#!/bin/bash
# Isolation (docs/specification.md §12 S01, §8.1 --self-test, §13): `flint --self-test` passes, and fails closed
# with status 3 when namespaces or seccomp are denied, naming the setting of the host that does, or the host has no AVX2 or a kernel
# before 6.8 (§3 D02), or the caller's hard limit of the stack is too low or that of core dumps cannot keep them, naming that; a worker cannot open a socket, start or execute a program,
# open the host's files or map executable memory; the network helper reports its isolation, reading a link
# among what it is refused; and the codec helper reports its own, with no network and only the bundled fonts.
#
#   sandbox_test.sh RUNTIME_FLINT ESCAPE_RUNTIME_FLINT ESCAPE DENY LACKING CORE_LIMIT
source "$(dirname "$0")/harness.sh"
rt=$(runtime "$1")
escape_rt=$(runtime "$2")
escape=$3
deny=$4
lacking=$5
core_limit=$6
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

# A host that refuses user namespaces by a setting of its own has it named.
refused_by() {
  local setting=$1 says=$2 status=0
  "$deny" "$setting" "$rt/flint" --self-test > "$work/out" 2> "$STDERR_FILE" || status=$?
  [ "$status" = 3 ] && [ ! -s "$work/out" ] || fail "refused_by ${setting%=*}: exited with $status"
  [ "$(cat "$STDERR_FILE")" = "{\"level\":\"error\",\"code\":\"SANDBOX\",\"message\":\"launcher: $says\"}" ] ||
    fail "refused_by ${setting%=*}: said $(cat "$STDERR_FILE")"
  echo "PASS refused_by ${setting%=*}"
}
refused_by user/max_user_namespaces=0 "the host allows no user namespaces: user.max_user_namespaces is 0"
if [ -e /proc/sys/kernel/unprivileged_userns_clone ]; then
  refused_by kernel/unprivileged_userns_clone=0 "the host allows only root user namespaces: kernel.unprivileged_userns_clone is 0"
fi
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
  refused_by kernel/apparmor_restrict_unprivileged_userns=1 "the host lets a program use user namespaces only by an AppArmor profile, and flint has none: kernel.apparmor_restrict_unprivileged_userns is not 0"
fi

# A host that flint does not run on (D02) has what it lacks named.
unmet() {
  local what=$1 says=$2 status=0
  "$lacking" "$what" "$rt/flint" --self-test > "$work/out" 2> "$STDERR_FILE" || status=$?
  [ "$status" = 3 ] && [ ! -s "$work/out" ] || fail "unmet $what: exited with $status"
  [ "$(cat "$STDERR_FILE")" = "{\"level\":\"error\",\"code\":\"STARTUP\",\"message\":\"launcher: $says\"}" ] ||
    fail "unmet $what: said $(cat "$STDERR_FILE")"
  echo "PASS unmet $what"
}
unmet avx2 "the host's processor lacks AVX2, which flint needs"
unmet kernel=6.7.12-generic "the host's kernel is Linux 6.7, and flint needs 6.8 or later"
unmet kernel=5.15.0 "the host's kernel is Linux 5.15, and flint needs 6.8 or later"
for release in 6.8.0 6.10.1 7.0.0-rc1; do
  out=$("$lacking" "kernel=$release" "$rt/flint" --self-test 2> "$STDERR_FILE") || fail "kernel $release: exited with $?"
  [[ $out == '{"selfTest":"passed",'* ]] || fail "kernel $release: printed $out"
  echo "PASS kernel $release"
done

# A caller's limit of the stack: one that may be raised is, and one that may not is named.
out=$(ulimit -S -s 4096 && "$rt/flint" --self-test 2> "$STDERR_FILE") || fail "stack: with a soft limit of 4 MiB it exited with $?"
[[ $out == '{"selfTest":"passed",'* ]] || fail "stack: printed $out"
status=0
out=$(ulimit -s 4096 && "$rt/flint" --self-test 2> "$STDERR_FILE") || status=$?
[ "$status" = 3 ] && [ -z "$out" ] || fail "stack: with a hard limit of 4 MiB it exited with $status and printed $out"
[ "$(cat "$STDERR_FILE")" = '{"level":"error","code":"STARTUP","message":"launcher: the hard limit of the stack (ulimit -H -s) is under the 16 MiB that flint needs"}' ] ||
  fail "stack: said $(cat "$STDERR_FILE")"
echo "PASS stack"

# A caller's limit of core dumps: 1 wherever it can be set, and a hard limit of 0 does only where dumps go to a file. The launcher's own function is given the
# pattern, so the host's stays as it is.
remedy='flint needs a hard limit of 1 byte or more, or none: with sudo by \"Defaults rlimit_core=default\" in sudoers, in a service by LimitCORE=infinity, in a container by its ulimit for core'
dumps() { # NAME HARD WANTED_OUTPUT WANTED_ERROR [PATTERN]
  local status=0 out
  out=$(ulimit -S -c 0 && ulimit -H -c "$2" && "$core_limit" "${@:5}" 2> "$STDERR_FILE") || status=$?
  [ "$out" = "$3" ] && [ "$(cat "$STDERR_FILE")" = "$4" ] && [ "$status" = "$([ -z "$4" ] && echo 0 || echo 3)" ] ||
    fail "core dumps, $1: exited with $status, printed '$out' and said $(cat "$STDERR_FILE")"
}
if [ "$(ulimit -H -c)" = 0 ]; then
  echo "not tried: a limit of 1, since this test's own hard limit is 0"
else
  dumps "a limit that can be set" "$(ulimit -H -c)" "1 1" "" '|/usr/share/apport/apport -p%p'
fi
for pattern in core '/var/crash/core.%p' ''; do dumps "0 and the file '$pattern'" 0 "0 0" "" "$pattern"; done
for pattern in '|/usr/share/apport/apport -p%p' '@/run/coredump.socket'; do
  dumps "0 and $pattern" 0 "" '{"level":"error","code":"STARTUP","message":"launcher: the hard limit of core dumps (ulimit -H -c) is 0, which kernel.core_pattern ignores here, since it gives them to a program. '"$remedy"'"}' "$pattern"
done
dumps "0 and a pattern that cannot be read" 0 "" '{"level":"error","code":"STARTUP","message":"launcher: the hard limit of core dumps (ulimit -H -c) is 0, and kernel.core_pattern, which says whether that keeps them, cannot be read. '"$remedy"'"}'
# flint itself with a hard limit of 0, by this host's own pattern.
status=0
out=$(ulimit -c 0 && "$rt/flint" --self-test 2> "$STDERR_FILE") || status=$?
if [[ $(cat /proc/sys/kernel/core_pattern) == [\|@]* ]]; then
  [ "$status" = 3 ] && [ -z "$out" ] && grep -q 'the hard limit of core dumps (ulimit -H -c) is 0' "$STDERR_FILE" || fail "core dumps: flint exited with $status, printed $out and said $(cat "$STDERR_FILE")"
else
  [ "$status" = 0 ] && [[ $out == '{"selfTest":"passed",'* ]] || fail "core dumps: flint exited with $status, printed $out and said $(cat "$STDERR_FILE")"
fi
echo "PASS core_dumps"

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
