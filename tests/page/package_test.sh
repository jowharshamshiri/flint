#!/bin/bash
# What the page gate has of its own is no part of the runtime that ships: its supervisor takes `http` origins that are names
# and opens windows for script alone, and
# its network helper finds WPT's names on loopback.
#
#   package_test.sh SHIPPED_FLINT GATE_FLINT
#
# Each check is made of both runtimes, and has to tell them apart. That the one which ships opens no window for script alone takes a page, and is in
# opened_test.py (`blocks`).
set -euo pipefail
work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}
shipped=$(dirname "$1") gate=$(dirname "$2")
fail() { echo "FAIL: $*" >&2; exit 1; }

for name in web-platform.test 25.0.0.1; do
  ! grep -rqaF "$name" "$shipped" || fail "the shipped runtime holds $name: $(grep -rlaF "$name" "$shipped")"
  grep -qaF "$name" "$gate/flint_network" || fail "the gate's network helper does not hold $name: this check sees nothing"
done
echo "PASS names"

for part in supervisor network; do
  ! cmp -s "$shipped/flint_$part" "$gate/flint_$part" || fail "both runtimes have one $part"
done
cmp "$shipped/flint_worker" "$gate/flint_worker" || fail "the gate runs another page worker than the one that ships"
echo "PASS programs"

printf '%s' '{"version":1,"allowOrigins":["http://web-platform.test:8000"]}' > "$work/named.json"
status=0
"$shipped/flint" run --config "$work/named.json" < /dev/null > "$work/out" 2> "$work/err" || status=$?
[ "$status" = 2 ] && [ ! -s "$work/out" ] || fail "the shipped runtime took an http origin that is a name (status $status)"
grep -q '"field":"allowOrigins\[0\]"' "$work/err" || fail "the refusal does not name the origin: $(cat "$work/err")"
"$gate/flint" run --config "$work/named.json" < /dev/null | grep -q '"event":"ready"' || fail "the gate's runtime refuses it too: this check sees nothing"
echo "PASS http_origin"
