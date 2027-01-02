#!/bin/bash
# Each rule of the configuration file (docs/specification.md §8.1; schemas/wire-v1.json "config"), one by one: a
# file that breaks it exits 2 with one INVALID_CONFIG diagnostic naming the field, and nothing starts. Files that
# keep every rule start a session.
#
#   config_test.sh RUNTIME_FLINT CA_PEM
source "$(dirname "$0")/harness.sh"
rt=$(runtime "$1")
pem=$2
dir=$work/configs
mkdir -p "$dir"

ok_origins='"allowOrigins":["https://127.0.0.1:8443"]'

# refused NAME FIELD CONTENT: FIELD is the field named, or - for the file as a whole.
refused() {
  local name=$1 field=$2 status=0
  config "$dir/$name.json" "$3"
  "$rt/flint" run --config "$dir/$name.json" < /dev/null > "$work/out" 2> "$STDERR_FILE" || status=$?
  [ "$status" = 2 ] || fail "$name: exited with $status, not 2"
  [ ! -s "$work/out" ] || fail "$name: wrote to standard output: $(cat "$work/out")"
  [ "$(wc -l < "$STDERR_FILE")" = 1 ] || fail "$name: standard error is not one line"
  if [ "$field" = - ]; then
    grep -qx '{"level":"error","code":"INVALID_CONFIG","message":"[^"]*"}' "$STDERR_FILE" ||
      fail "$name: not an INVALID_CONFIG diagnostic without a field: $(cat "$STDERR_FILE")"
  else
    local line
    line=$(cat "$STDERR_FILE")
    [[ $line == "{\"level\":\"error\",\"code\":\"INVALID_CONFIG\",\"field\":\"$field\",\"message\":\""*'"}' ]] ||
      fail "$name: not an INVALID_CONFIG diagnostic for $field: $line"
  fi
  echo "PASS $name"
}

# The file as a whole.
status=0
"$rt/flint" run --config "$dir/absent.json" < /dev/null > /dev/null 2> "$STDERR_FILE" || status=$?
[ "$status" = 2 ] && grep -q '"code":"INVALID_CONFIG"' "$STDERR_FILE" || fail "absent file: status $status"
echo "PASS file_absent"
big="{\"version\":1,$ok_origins}$(printf '%*s' 65537 '')"
refused file_over_64KiB - "$big"
refused file_not_utf8 - $'{"version":1,"allowOrigins":["https://\xff.example"]}'
refused file_not_json - '{"version":1,'
refused file_not_object - '[{"version":1}]'
refused file_two_values - "{\"version\":1,$ok_origins} {}"
refused file_repeated_key - "{\"version\":1,\"version\":1,$ok_origins}"
refused unknown_field proxy "{\"version\":1,$ok_origins,\"proxy\":\"http://p\"}"
refused unknown_field_tls tlsVerify "{\"version\":1,$ok_origins,\"tlsVerify\":false}"

# version
refused version_missing version "{$ok_origins}"
refused version_2 version "{\"version\":2,$ok_origins}"
refused version_string version "{\"version\":\"1\",$ok_origins}"
refused version_fraction version "{\"version\":1.0,$ok_origins}"

# allowOrigins
refused origins_missing allowOrigins '{"version":1}'
refused origins_not_array allowOrigins '{"version":1,"allowOrigins":"https://127.0.0.1:8443"}'
refused origins_empty allowOrigins '{"version":1,"allowOrigins":[]}'
many=$(for i in $(seq 1 65); do printf '"https://h%d.example",' "$i"; done)
refused origins_65 allowOrigins "{\"version\":1,\"allowOrigins\":[${many%,}]}"
refused origin_not_string 'allowOrigins[0]' '{"version":1,"allowOrigins":[8443]}'
refused origin_repeated 'allowOrigins[1]' '{"version":1,"allowOrigins":["https://a.example","https://a.example"]}'
n=0
for origin in 'https://A.example' 'https://a.example/' 'https://a.example:443' 'http://127.0.0.1:80' \
  'ftp://a.example' 'https://*.example' 'https://a.example:0' 'https://a.example:65536' 'https://a.example:08443' \
  'https://127.000.0.1' 'https://[::0:1]' 'https://[0:0:0:0:0:0:0:1]' 'https://[::1' 'https://user@a.example' \
  'https://a.example?q' 'https://-a.example' 'https://a..example' 'https://1.2.3' 'https://a.example.'; do
  n=$((n + 1))
  refused "origin_noncanonical_$n" 'allowOrigins[1]' \
    "{\"version\":1,\"allowOrigins\":[\"https://ok.example\",\"$origin\"]}"
done
refused origin_http_not_loopback 'allowOrigins[0]' '{"version":1,"allowOrigins":["http://a.example"]}'
refused origin_http_not_loopback_ip 'allowOrigins[0]' '{"version":1,"allowOrigins":["http://10.0.0.1:8080"]}'

# viewport
refused viewport_not_object viewport "{\"version\":1,$ok_origins,\"viewport\":[1280,720]}"
refused viewport_unknown viewport.depth "{\"version\":1,$ok_origins,\"viewport\":{\"width\":1,\"height\":1,\"depth\":1}}"
refused viewport_width_missing viewport.width "{\"version\":1,$ok_origins,\"viewport\":{\"height\":720}}"
refused viewport_height_missing viewport.height "{\"version\":1,$ok_origins,\"viewport\":{\"width\":1280}}"
refused viewport_width_0 viewport.width "{\"version\":1,$ok_origins,\"viewport\":{\"width\":0,\"height\":720}}"
refused viewport_width_1921 viewport.width "{\"version\":1,$ok_origins,\"viewport\":{\"width\":1921,\"height\":720}}"
refused viewport_height_0 viewport.height "{\"version\":1,$ok_origins,\"viewport\":{\"width\":1280,\"height\":0}}"
refused viewport_height_1081 viewport.height "{\"version\":1,$ok_origins,\"viewport\":{\"width\":1280,\"height\":1081}}"
refused viewport_width_fraction viewport.width "{\"version\":1,$ok_origins,\"viewport\":{\"width\":12.5,\"height\":720}}"
refused viewport_width_string viewport.width "{\"version\":1,$ok_origins,\"viewport\":{\"width\":\"1280\",\"height\":720}}"

# timeoutMs
refused timeout_99 timeoutMs "{\"version\":1,$ok_origins,\"timeoutMs\":99}"
refused timeout_60001 timeoutMs "{\"version\":1,$ok_origins,\"timeoutMs\":60001}"
refused timeout_negative timeoutMs "{\"version\":1,$ok_origins,\"timeoutMs\":-1}"
refused timeout_string timeoutMs "{\"version\":1,$ok_origins,\"timeoutMs\":\"30000\"}"

# events
refused events_word events "{\"version\":1,$ok_origins,\"events\":\"yes\"}"
refused events_number events "{\"version\":1,$ok_origins,\"events\":1}"

# maxParallelRequests
refused parallel_0 maxParallelRequests "{\"version\":1,$ok_origins,\"maxParallelRequests\":0}"
refused parallel_9 maxParallelRequests "{\"version\":1,$ok_origins,\"maxParallelRequests\":9}"
refused parallel_exponent maxParallelRequests "{\"version\":1,$ok_origins,\"maxParallelRequests\":8e0}"

# limits: each member from its default to its bound
refused limits_not_object limits "{\"version\":1,$ok_origins,\"limits\":512}"
refused limits_unknown limits.memory "{\"version\":1,$ok_origins,\"limits\":{\"memory\":1024}}"
limited='memoryMiB:512:2048 heapMiB:128:512 scriptMiB:16:64 decodedMiB:64:256 timers:256:4096 taskSteps:10000000:100000000 requests:512:4096 styleSheets:100:1000'
for member in $limited; do
  IFS=: read -r name least most <<< "$member"
  n=0
  for value in $((least - 1)) $((most + 1)) "\"$least\"" 1.5 "$least.0" null; do
    n=$((n + 1))
    refused "limits_${name}_$n" "limits.$name" "{\"version\":1,$ok_origins,\"limits\":{\"$name\":$value}}"
  done
done

# caBundle
refused ca_empty caBundle "{\"version\":1,$ok_origins,\"caBundle\":\"\"}"
refused ca_not_string caBundle "{\"version\":1,$ok_origins,\"caBundle\":true}"
refused ca_nul caBundle "{\"version\":1,$ok_origins,\"caBundle\":\"a\\u0000b\"}"
refused ca_absent caBundle "{\"version\":1,$ok_origins,\"caBundle\":\"no-such.pem\"}"
printf 'not a certificate\n' > "$dir/not.pem"
refused ca_not_pem caBundle "{\"version\":1,$ok_origins,\"caBundle\":\"not.pem\"}"

# timeZone and locale: a string of 1 to 64 bytes, and one that the package has
refused zone_empty timeZone "{\"version\":1,$ok_origins,\"timeZone\":\"\"}"
refused zone_not_string timeZone "{\"version\":1,$ok_origins,\"timeZone\":0}"
refused zone_long timeZone "{\"version\":1,$ok_origins,\"timeZone\":\"$(printf %065d 0)\"}"
refused zone_unknown timeZone "{\"version\":1,$ok_origins,\"timeZone\":\"Mars/Base\"}"
refused zone_abbreviation timeZone "{\"version\":1,$ok_origins,\"timeZone\":\"CEST\"}"
refused locale_empty locale "{\"version\":1,$ok_origins,\"locale\":\"\"}"
refused locale_not_string locale "{\"version\":1,$ok_origins,\"locale\":null}"
refused locale_unknown locale "{\"version\":1,$ok_origins,\"locale\":\"xx-US\"}"
refused locale_without_region locale "{\"version\":1,$ok_origins,\"locale\":\"fa\"}"
refused locale_case locale "{\"version\":1,$ok_origins,\"locale\":\"fa-ir\"}"
refused locale_region locale "{\"version\":1,$ok_origins,\"locale\":\"fa-US\"}"
{ cat "$pem"; head -c $((4 * 1024 * 1024)) /dev/zero | tr '\0' 'A'; } > "$dir/big.pem"
refused ca_over_4MiB caBundle "{\"version\":1,$ok_origins,\"caBundle\":\"big.pem\"}"

# Files that keep every rule start a session, which closes cleanly.
accepted() {
  local name=$1
  config "$dir/$name.json" "$2"
  start_ready "$rt" "$dir/$name.json"
  send '{"id":"1","method":"info","params":{}}'
  receive
  [[ $REPLY == *"\"viewport\":$3"* ]] || fail "$name: info is $REPLY"
  send '{"id":"2","method":"close","params":{}}'
  receive
  [ "$REPLY" = '{"id":"2","ok":true,"result":{}}' ] || fail "$name: close answered $REPLY"
  finish
  [ "$STATUS" = 0 ] || fail "$name: exited with $STATUS"
  echo "PASS $name"
}
cp "$pem" "$dir/fixture-ca.pem"
accepted minimal "{\"version\":1,$ok_origins}" '{"width":1280,"height":720}'
accepted specification_example '{
  "version": 1,
  "allowOrigins": ["https://127.0.0.1:8443"],
  "viewport": {"width": 1280, "height": 720},
  "timeoutMs": 30000,
  "maxParallelRequests": 8,
  "caBundle": "./fixture-ca.pem",
  "timeZone": "UTC",
  "locale": "en-US"
}' '{"width":1280,"height":720}'
accepted bounds '{"version":1,"allowOrigins":["http://127.0.0.1:8080","https://[::1]:8443","http://[::1]","https://xn--bcher-kva.example","https://10.1.2.3:1"],"viewport":{"width":1920,"height":1080},"timeoutMs":100,"maxParallelRequests":1}' '{"width":1920,"height":1080}'
for side in 2 3; do
  all=$(for member in $limited; do printf '"%s":%s,' "$(cut -d: -f1 <<< "$member")" "$(cut -d: -f$side <<< "$member")"; done)
  accepted "limits_all_at_$side" "{\"version\":1,$ok_origins,\"limits\":{${all%,}}}" '{"width":1280,"height":720}'
done
accepted limits_none "{\"version\":1,$ok_origins,\"limits\":{}}" '{"width":1280,"height":720}'
accepted smallest_viewport "{\"version\":1,$ok_origins,\"viewport\":{\"width\":1,\"height\":1},\"timeoutMs\":60000}" '{"width":1,"height":1}'
