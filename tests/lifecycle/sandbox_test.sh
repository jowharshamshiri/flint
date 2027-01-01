#!/bin/bash
# Isolation (docs/specification.md §12 S01, §8.1 --self-test, §13): `flint --self-test` passes, and fails closed
# with status 3 when namespaces or seccomp are denied, naming the setting of the host that does, or the host has no AVX2 or a kernel
# before 6.8 (§3 D02), or the caller's hard limit of the stack is too low, naming that; a hard limit of 0 on core dumps does not
# keep it from starting; a worker cannot open a socket, start or execute a program, open the host's files, map executable memory or have
# itself leave a core dump, nor reach a desktop, its host or another process, with a view as without; the network helper reports its isolation, reading a link
# among what it is refused; and the codec helper reports its own, with no network and only the bundled fonts.
#
#   sandbox_test.sh RUNTIME_FLINT ESCAPE_RUNTIME_FLINT ESCAPE DENY LACKING
source "$(dirname "$0")/harness.sh"
rt=$(runtime "$1")
escape_rt=$(runtime "$2")
escape=$3
deny=$4
lacking=$5
plain_config "$work/flint.json"

out=$("$rt/flint" --self-test 2> "$STDERR_FILE") || fail "--self-test exited with $?: $out"
[[ $out == '{"selfTest":"passed","checks":{'*'}}' ]] || fail "--self-test printed $out"
[[ $out != *false* ]] || fail "--self-test passed with a failed check: $out"
for check in supervisor.socketRefused supervisor.writeRefused supervisor.noNewPrivs supervisor.undumpable supervisor.intlReadable worker.started worker.answered \
  worker.pidNamespace worker.parentHidden worker.userNamespace worker.noNewPrivs worker.undumpable worker.socketRefused \
  worker.openRefused worker.intlReadable worker.ended network.started network.answered network.pidNamespace network.parentHidden \
  network.userNamespace network.noNewPrivs network.undumpable network.hostFilesHidden network.execRefused network.bindRefused \
  network.readlinkRefused network.readlinkatRefused network.ended codec.started codec.answered codec.pidNamespace \
  codec.parentHidden codec.userNamespace codec.noNewPrivs codec.undumpable codec.hostFilesHidden codec.writeRefused \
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
if (ulimit -s 4096 && ulimit -s 16384) 2> /dev/null; then
  # The host's root may raise a hard limit too.
  [ "$status" = 0 ] && [[ $out == '{"selfTest":"passed",'* ]] || fail "stack: with a hard limit of 4 MiB that may be raised it exited with $status and printed $out"
else
  [ "$status" = 3 ] && [ -z "$out" ] || fail "stack: with a hard limit of 4 MiB it exited with $status and printed $out"
  [ "$(cat "$STDERR_FILE")" = '{"level":"error","code":"STARTUP","message":"launcher: the hard limit of the stack (ulimit -H -s) is under the 16 MiB that flint needs"}' ] ||
    fail "stack: said $(cat "$STDERR_FILE")"
fi
echo "PASS stack"

# A caller's hard limit of core dumps of 0, as sudo sets it, is no matter to flint, whatever kernel.core_pattern is.
out=$(ulimit -c 0 && "$rt/flint" --self-test 2> "$STDERR_FILE") || fail "core dumps: with a hard limit of 0 it exited with $?"
[[ $out == '{"selfTest":"passed",'* ]] || fail "core dumps: printed $out"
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

# With a view too: the host's streams are the supervisor's, and the worker has neither.
mkfifo "$work/to" "$work/of"
exec 3<> "$work/to" 4<> "$work/of"
export DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=$work
start_ready "$escape_rt" "$work/flint.json" --view
held() { find "/proc/$1/fd" -lname "$work/to" -o -lname "$work/of" | wc -l; }
# Linux shows the descriptors of a process that leaves no core dump, as each of flint's programs is, to the host's root alone. The child in the
# worker's place is none of those, so any user sees what that place was given.
shows() { [ -r "/proc/$1/fd" ] && [ -x "/proc/$1/fd" ]; }
unseen=
# The test holds both itself: a look finds them where they are.
[ "$(held $$)" = 2 ] || fail "view_hidden: a look at descriptors does not find the host's streams"
supervisor=$(supervisor_of "$LAUNCHER_PID")
[ -n "$supervisor" ] || fail "view_hidden: there is no supervisor"
if shows "$supervisor"; then
  [ "$(held "$supervisor")" = 2 ] || fail "view_hidden: the supervisor has not the view's streams"
else
  unseen="the supervisor"
fi
seen=0
for pid in $(worker_of "$LAUNCHER_PID"); do
  name=$(cat "/proc/$pid/comm")
  if shows "$pid"; then
    [ "$(held "$pid")" = 0 ] || fail "view_hidden: $name has a stream of the host's"
    [ "$name" != flint_worker ] || seen=1
  else
    unseen+="${unseen:+, }$name"
  fi
done
[ "$seen" = 1 ] || fail "view_hidden: the worker's descriptors were not looked at"
if shows "$LAUNCHER_PID"; then
  [ "$(held "$LAUNCHER_PID")" = 0 ] || fail "view_hidden: the launcher kept a stream of the host's"
else
  unseen+="${unseen:+, }the launcher"
fi
send '{"id":"1","method":"close","params":{}}'
receive
finish
exec 3>&- 4>&-
[ "$STATUS" = 0 ] || fail "view_hidden: exited with $STATUS"
[ -z "$unseen" ] || echo "NOT LOOKED AT view_hidden: this user may not see the descriptors of $unseen"
echo "PASS view_hidden"
