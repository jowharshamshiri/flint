#!/bin/bash
# Checks that crates/font/src/unicode.rt is what crates/font/tables/generate.py makes from deps.lock's Unicode files:
# check.sh PYTHON GENERATE TABLES LINE_BREAK EAST_ASIAN_WIDTH EMOJI_DATA UNICODE_DATA, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/unicode.XXXXXX")
"$(path "$1")" -I "$(path "$2")" "$(path "$4")" "$(path "$5")" "$(path "$6")" "$(path "$7")" > "$generated"
if ! cmp -s "$generated" "$(path "$3")"; then
  echo "crates/font/src/unicode.rt is not what crates/font/tables/generate.py makes from deps.lock's files:" >&2
  diff "$generated" "$(path "$3")" | head -n 20 >&2
  exit 1
fi
echo "crates/font/src/unicode.rt is generated from deps.lock's Unicode 18.0.0 files"
