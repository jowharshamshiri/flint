#!/bin/bash
# Checks that crates/session/src/suffixes.rt is what crates/session/tables/generate.py makes from deps.lock's Public
# Suffix List: check.sh PYTHON GENERATE TABLES LIST, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/suffixes.XXXXXX")
"$runfiles/$1" -I "$runfiles/$2" "$runfiles/$4" > "$generated"
if ! cmp -s "$generated" "$runfiles/$3"; then
  echo "crates/session/src/suffixes.rt is not what crates/session/tables/generate.py makes from deps.lock's list:" >&2
  diff "$generated" "$runfiles/$3" | head -n 20 >&2
  exit 1
fi
echo "crates/session/src/suffixes.rt is generated from deps.lock's Public Suffix List"
