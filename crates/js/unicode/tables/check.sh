#!/bin/bash
# Checks that crates/js/unicode/src/tables.rt is what crates/js/unicode/tables/generate.py makes from deps.lock's
# unicode17-* files: check.sh PYTHON GENERATE TABLES DATA DERIVED_CORE, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/tables.XXXXXX")
"$(path "$1")" -I "$(path "$2")" "$(path "$4")" "$(path "$5")" > "$generated"
if ! cmp -s "$generated" "$(path "$3")"; then
  echo "crates/js/unicode/src/tables.rt is not what crates/js/unicode/tables/generate.py makes from deps.lock's files:" >&2
  diff "$generated" "$(path "$3")" | head -n 20 >&2
  exit 1
fi
echo "crates/js/unicode/src/tables.rt is generated from deps.lock's Unicode 17.0.0 files"
