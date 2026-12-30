#!/bin/bash
# Checks that a generated source of the flint_webapi crate is what its generator makes from deps.lock's WPT snapshot:
# check.sh PYTHON GENERATOR SOURCE INPUT, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
generated=$(mktemp "${TEST_TMPDIR:?}/generated.XXXXXX")
"$runfiles/$1" -I "$runfiles/$2" "$runfiles/$4" > "$generated"
if ! cmp -s "$generated" "$runfiles/$3"; then
  echo "$3 is not what $2 makes from $4:" >&2
  diff "$generated" "$runfiles/$3" | head -n 20 >&2
  exit 1
fi
echo "$3 is what $2 makes from the locked snapshot"
