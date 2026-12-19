#!/bin/bash
# Checks that crates/policy/src/unicode.rt is what crates/policy/tables/generate.py makes from deps.lock's Unicode
# files: check.sh PYTHON GENERATE TABLES IDNA DATA NORMALIZATION BIDI JOINING, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/unicode.XXXXXX")
"$(path "$1")" -I "$(path "$2")" "$(path "$4")" "$(path "$5")" "$(path "$6")" "$(path "$7")" "$(path "$8")" > "$generated"
if ! cmp -s "$generated" "$(path "$3")"; then
  echo "crates/policy/src/unicode.rt is not what crates/policy/tables/generate.py makes from deps.lock's files:" >&2
  diff "$generated" "$(path "$3")" | head -n 20 >&2
  exit 1
fi
echo "crates/policy/src/unicode.rt is generated from deps.lock's Unicode 18.0.0 files"
