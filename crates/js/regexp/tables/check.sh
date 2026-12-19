#!/bin/bash
# Checks that crates/js/regexp/src/tables.rt is what crates/js/regexp/tables/generate.py makes from deps.lock's
# unicode17-* files: check.sh PYTHON GENERATE TABLES DATA..., each a runfiles path, DATA in generate.py's order.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
python=$1
generate=$2
tables=$3
shift 3
data=()
for each in "$@"; do
  data+=("$(path "$each")")
done
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/tables.XXXXXX")
"$(path "$python")" -I "$(path "$generate")" "${data[@]}" > "$generated"
if ! cmp -s "$generated" "$(path "$tables")"; then
  echo "crates/js/regexp/src/tables.rt is not what crates/js/regexp/tables/generate.py makes from deps.lock's files:" >&2
  diff "$generated" "$(path "$tables")" | head -n 20 | cut -c 1-200 >&2
  exit 1
fi
echo "crates/js/regexp/src/tables.rt is generated from deps.lock's Unicode 17.0.0 files"
