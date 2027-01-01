#!/bin/bash
# `flint --version` prints its one line; every other command line is refused with status 2 and a JSON diagnostic
# on standard error (docs/specification.md §8.1).
#
#   cli_test.sh RUNTIME_FLINT RELEASE
source "$(dirname "$0")/harness.sh"
rt=$(runtime "$1") release=$2

out=$("$rt/flint" --version 2> "$STDERR_FILE") || fail "--version exited with $?"
[ "$out" = "flint $release protocol=1" ] || fail "--version printed \"$out\""
[ ! -s "$STDERR_FILE" ] || fail "--version wrote to standard error"
echo "PASS version"

refused() {
  local name=$1 status=0
  shift
  out=$("$rt/flint" "$@" < /dev/null 2> "$STDERR_FILE") || status=$?
  [ "$status" = 2 ] || fail "$name: exited with $status, not 2"
  [ -z "$out" ] || fail "$name: wrote \"$out\" to standard output"
  [ "$(wc -l < "$STDERR_FILE")" = 1 ] || fail "$name: standard error is not one line"
  grep -qx '{"level":"error","code":"INVALID_ARGUMENTS","message":"[^"]*"}' "$STDERR_FILE" ||
    fail "$name: not an INVALID_ARGUMENTS diagnostic: $(cat "$STDERR_FILE")"
  echo "PASS $name"
}

refused no_arguments
refused unknown_option --bogus
refused version_with_more --version extra
refused self_test_with_more --self-test extra
refused run_alone run
refused run_without_path run --config
refused run_with_more run --config a.json b
refused run_misspelled run --conf a.json
refused run_with_more_than_a_view run --config a.json --view more
# A view's two streams are the caller's, at descriptors 3 and 4.
refused run_with_a_view_without_streams run --config a.json --view 3<&- 4>&-
refused run_with_a_view_without_its_output run --config a.json --view 3< /dev/null 4>&-
refused config_first --config a.json run
