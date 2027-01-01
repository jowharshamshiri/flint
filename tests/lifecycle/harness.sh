#!/bin/bash
# The harness of flint's lifecycle tests: source it. It runs a runtime folder's `flint` (runtime/package.bzl) as
# a coprocess and talks JSON Lines to it.
#
#   start RUNTIME CONFIG [ARGUMENT...]   starts `RUNTIME/flint run --config CONFIG ARGUMENT...`; LAUNCHER_PID is the launcher's pid
#   send LINE              writes one line to its standard input
#   receive                reads one line of its standard output into REPLY, waiting at most 10 s
#   finish                 closes its input and waits for it; STATUS is its exit status
#   children PID           the pids of PID's children
#   gone PID...            whether every PID has ended (a zombie has)
#   config FILE JSON       writes a configuration file

set -euo pipefail

work=${TEST_TMPDIR:?Bazel sets TEST_TMPDIR}
STDERR_FILE=$work/stderr

fail() {
  echo "FAIL: $*" >&2
  [ ! -s "$STDERR_FILE" ] || { echo "flint's standard error:" >&2; cat "$STDERR_FILE" >&2; }
  exit 1
}

# The runtime folder in the runfiles, from the rootpath of its `flint`.
runtime() {
  dirname "$1"
}

config() {
  printf '%s' "$2" > "$1"
}

start() {
  : > "$STDERR_FILE"
  coproc FLINT { exec "$1/flint" run --config "${@:2}" 2> "$STDERR_FILE"; }
  LAUNCHER_PID=$FLINT_PID
  # Bash may drop FLINT once the coprocess ends, so the test keeps copies; the originals are closed, so that
  # closing FLINT_IN is the end of flint's input.
  exec {FLINT_IN}>&"${FLINT[1]}" {FLINT_OUT}<&"${FLINT[0]}"
  eval "exec ${FLINT[1]}>&- ${FLINT[0]}<&-"
}

send() {
  printf '%s\n' "$1" >&"$FLINT_IN"
}

receive() {
  REPLY=
  read -r -t 10 -u "$FLINT_OUT" REPLY || fail "no line from flint within 10 s"
}

finish() {
  exec {FLINT_IN}>&-
  STATUS=0
  wait "$LAUNCHER_PID" || STATUS=$?
}

children() {
  ps -o pid= --ppid "$1" | tr -d ' ' || true
}

gone() {
  local pid state
  for pid; do
    state=$(awk '{ print $3 }' "/proc/$pid/stat" 2> /dev/null || true)
    [ -z "$state" ] || [ "$state" = Z ] || return 1
  done
}

# Waits up to SECONDS for every PID to end.
gone_within() {
  local seconds=$1 started
  shift
  started=$(date +%s%N)
  until gone "$@"; do
    [ $(($(date +%s%N) - started)) -lt $((seconds * 1000000000)) ] || return 1
    sleep 0.02
  done
}

# A valid configuration for tests that do not test the configuration.
plain_config() {
  config "$1" '{"version":1,"allowOrigins":["https://127.0.0.1:8443"]}'
}

# Starts flint and reads its ready line.
start_ready() {
  start "$@"
  receive
  [[ $REPLY =~ ^\{\"event\":\"ready\",\"version\":1,\"session\":\"[0-9a-f]{32}\"\}$ ]] || fail "not a ready line: $REPLY"
}

# How many PID namespaces PID is in, as /proc here sees them.
depth() {
  grep '^NSpid:' "/proc/$1/status" | awk '{ print NF - 1 }'
}

# The child of flint that is in a PID namespace of its own: the worker; and the one that is not: the supervisor.
worker_of() {
  local pid own
  own=$(depth "$1")
  for pid in $(children "$1"); do
    [ "$(depth "$pid")" != $((own + 1)) ] || echo "$pid"
  done
}
supervisor_of() {
  local pid own
  own=$(depth "$1")
  for pid in $(children "$1"); do
    [ "$(depth "$pid")" != "$own" ] || echo "$pid"
  done
}
