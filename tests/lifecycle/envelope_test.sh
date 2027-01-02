#!/bin/bash
# The external protocol's envelope (docs/specification.md §8.2): a malformed line is answered INVALID_REQUEST with
# id null and consumed; a reused id among the last 1024 requests is DUPLICATE_ID; an unknown method or parameter is
# INVALID_REQUEST with the request's id; an object with a repeated key is malformed; a line over 16 MiB is answered
# with a bounded error and closes the connection: an orderly close, status 0.
#
#   envelope_test.sh RUNTIME_FLINT RELEASE
source "$(dirname "$0")/harness.sh"
rt=$(runtime "$1") release=$2
plain_config "$work/flint.json"

# expect NAME LINE RESPONSE: sends LINE and expects exactly RESPONSE, whatever its message says.
expect() {
  send "$2"
  receive
  local shape
  shape=$(sed -E 's/"message":"([^"\\]|\\.)*"/"message":"…"/' <<< "$REPLY")
  [ "$shape" = "$3" ] || fail "$1: answered $REPLY, not $3"
  echo "PASS $1"
}

null_invalid='{"id":null,"ok":false,"error":{"code":"INVALID_REQUEST","message":"…"}}'
invalid() { echo "{\"id\":\"$1\",\"ok\":false,\"error\":{\"code\":\"INVALID_REQUEST\",\"message\":\"…\"}}"; }

start_ready "$rt" "$work/flint.json"

# Malformed lines: each is consumed, and the next line is read.
expect malformed_truncated '{"id":"1","method":"info"' "$null_invalid"
expect malformed_not_json 'info' "$null_invalid"
expect malformed_array '[{"id":"1","method":"info","params":{}}]' "$null_invalid"
expect malformed_trailing '{"id":"1","method":"info","params":{}} x' "$null_invalid"
expect malformed_bad_utf8 $'{"id":"1","method":"info","params":{"\xc0\xaf":1}}' "$null_invalid"
expect malformed_lone_surrogate '{"id":"1","method":"navigate","params":{"url":"\ud800"}}' "$null_invalid"
expect id_missing '{"method":"info","params":{}}' "$null_invalid"
expect id_empty '{"id":"","method":"info","params":{}}' "$null_invalid"
expect id_number '{"id":1,"method":"info","params":{}}' "$null_invalid"
expect id_bad_character '{"id":"a.b","method":"info","params":{}}' "$null_invalid"
expect id_65 "{\"id\":\"$(printf 'a%.0s' $(seq 65))\",\"method\":\"info\",\"params\":{}}" "$null_invalid"

# A repeated key makes a line malformed, at the top or nested.
expect duplicate_key_top '{"id":"2","id":"3","method":"info","params":{}}' "$null_invalid"
expect duplicate_key_nested '{"id":"4","method":"viewport","params":{"width":800,"height":600,"width":800}}' "$null_invalid"
expect duplicate_key_escaped '{"id":"5","method":"info","params":{},"\u0070arams":{}}' "$null_invalid"

# Unknown methods, members and parameters keep the request's id.
expect unknown_method '{"id":"6","method":"fly","params":{}}' "$(invalid 6)"
expect unknown_member '{"id":"7","method":"info","params":{},"extra":1}' "$(invalid 7)"
expect unknown_parameter '{"id":"8","method":"info","params":{"verbose":true}}' "$(invalid 8)"
expect params_missing '{"id":"9","method":"info"}' "$(invalid 9)"
expect params_not_object '{"id":"10","method":"info","params":[]}' "$(invalid 10)"
expect parameter_out_of_range '{"id":"11","method":"viewport","params":{"width":1921,"height":600}}' "$(invalid 11)"
expect parameter_missing '{"id":"12","method":"viewport","params":{"width":800}}' "$(invalid 12)"
expect key_unknown '{"id":"13","method":"key","params":{"key":"F5"}}' "$(invalid 13)"
expect wait_bad_state '{"id":"14","method":"wait","params":{"selector":"p","state":"gone"}}' "$(invalid 14)"

# Duplicate ids: a reused id among the last 1024 is refused and changes nothing, even if it was refused before.
send '{"id":"first","method":"info","params":{}}'
receive
[[ $REPLY =~ ^\{\"id\":\"first\",\"ok\":true,\"result\":\{\"version\":\"${release//./\\.}\",\"protocol\":1,\"session\":\"[0-9a-f]{32}\",\"state\":\"Idle\",\"url\":null,\"generation\":null,\"viewport\":\{\"width\":1280,\"height\":720\},\"refused\":\{\"origins\":\[\],\"more\":0\}\}\}$ ]] ||
  fail "info answered $REPLY"
echo "PASS info"
expect duplicate_id '{"id":"first","method":"info","params":{}}' \
  '{"id":"first","ok":false,"error":{"code":"DUPLICATE_ID","message":"…"}}'
expect duplicate_of_refused '{"id":"6","method":"info","params":{}}' \
  '{"id":"6","ok":false,"error":{"code":"DUPLICATE_ID","message":"…"}}'
expect duplicate_viewport_changes_nothing '{"id":"first","method":"viewport","params":{"width":800,"height":600}}' \
  '{"id":"first","ok":false,"error":{"code":"DUPLICATE_ID","message":"…"}}'
send '{"id":"check","method":"info","params":{}}'
receive
[[ $REPLY == *'"viewport":{"width":1280,"height":720}'* ]] || fail "a duplicate changed the viewport: $REPLY"
# After 1024 more requests, "first" is out of the window.
for i in $(seq 1 1024); do send "{\"id\":\"w$i\",\"method\":\"back\",\"params\":{}}"; done
for i in $(seq 1 1024); do receive; done
[ "$REPLY" = '{"id":"w1024","ok":false,"error":{"code":"NO_HISTORY","message":"there is no history to move through"}}' ] ||
  fail "the window's last answer was $REPLY"
send '{"id":"first","method":"info","params":{}}'
receive
[[ $REPLY == '{"id":"first","ok":true,'* ]] || fail "an id older than the window was refused: $REPLY"
echo "PASS duplicate_window"

# The state machine of an Idle session.
expect no_document '{"id":"20","method":"query","params":{"selector":"#a"}}' \
  '{"id":"20","ok":false,"error":{"code":"NO_DOCUMENT","message":"…"}}'
expect no_history '{"id":"21","method":"forward","params":{}}' \
  '{"id":"21","ok":false,"error":{"code":"NO_HISTORY","message":"…"}}'
expect viewport '{"id":"22","method":"viewport","params":{"width":800,"height":600}}' \
  '{"id":"22","ok":true,"result":{"width":800,"height":600}}'
send '{"id":"23","method":"info","params":{}}'
receive
[[ $REPLY == *'"state":"Idle"'*'"viewport":{"width":800,"height":600}'* ]] || fail "info after viewport: $REPLY"
echo "PASS viewport_applied"

# An oversized line: one bounded error, then the connection closes and every child ends.
kids=$(children "$LAUNCHER_PID")
{ head -c $((16 * 1024 * 1024 + 1)) /dev/zero | tr '\0' 'a'; } >&"$FLINT_IN" 2> /dev/null || true
receive
[ "$REPLY" = '{"id":null,"ok":false,"error":{"code":"INVALID_REQUEST","message":"a line must be at most 16 MiB; the connection is closed"}}' ] ||
  fail "an oversized line was answered $REPLY"
STATUS=0
wait "$LAUNCHER_PID" || STATUS=$?
[ "$STATUS" = 0 ] || fail "an oversized line ended flint with $STATUS, not 0"
gone_within 2 $kids || fail "children outlived flint: $kids"
echo "PASS oversized_line"

# A line of exactly 16 MiB is read whole, and refused only as JSON.
start_ready "$rt" "$work/flint.json"
{ head -c $((16 * 1024 * 1024)) /dev/zero | tr '\0' ' '; echo; } >&"$FLINT_IN"
receive
[ "$(sed -E 's/"message":"[^"]*"/"message":"…"/' <<< "$REPLY")" = "$null_invalid" ] || fail "a 16 MiB line was answered $REPLY"
send '{"id":"x","method":"close","params":{}}'
receive
finish
[ "$STATUS" = 0 ] || fail "close ended flint with $STATUS"
echo "PASS line_of_16MiB"
