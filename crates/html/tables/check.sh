#!/bin/bash
# Checks that crates/html/src/entities.rt is what crates/html/tables/generate.py makes from the WPT snapshot's
# named character references: check.sh PYTHON GENERATE ENTITIES DATA, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/entities.XXXXXX")
"$(path "$1")" -I "$(path "$2")" "$(path "$4")" > "$generated"
if ! cmp -s "$generated" "$(path "$3")"; then
  echo "crates/html/src/entities.rt is not what crates/html/tables/generate.py makes from the snapshot:" >&2
  diff "$generated" "$(path "$3")" | head -n 20 >&2
  exit 1
fi
echo "crates/html/src/entities.rt is generated from WPT 6b199f22's named character references"
