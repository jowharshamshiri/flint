#!/bin/bash
# Checks that crates/policy/src/unicode.rt is what crates/policy/tables/generate.py makes from deps.lock's IDNA
# Mapping Table: check.sh PYTHON GENERATE TABLES IDNA, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/unicode.XXXXXX")
"$(path "$1")" -I "$(path "$2")" "$(path "$4")" > "$generated"
if ! cmp -s "$generated" "$(path "$3")"; then
  echo "crates/policy/src/unicode.rt is not what crates/policy/tables/generate.py makes from deps.lock's file:" >&2
  diff "$generated" "$(path "$3")" | head -n 20 >&2
  exit 1
fi
echo "crates/policy/src/unicode.rt is generated from deps.lock's unicode-idna-mapping"
