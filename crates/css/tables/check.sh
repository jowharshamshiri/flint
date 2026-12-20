#!/bin/bash
# Checks that crates/css/src/colors.rt is what crates/css/tables/generate.py makes from the CSS Color 4 draft of
# deps.lock's csswg-drafts snapshot: check.sh PYTHON GENERATE COLORS DRAFT, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/colors.XXXXXX")
"$(path "$1")" -I "$(path "$2")" "$(path "$4")" > "$generated"
if ! cmp -s "$generated" "$(path "$3")"; then
  echo "crates/css/src/colors.rt is not what crates/css/tables/generate.py makes from the draft:" >&2
  diff "$generated" "$(path "$3")" | head -n 20 >&2
  exit 1
fi
echo "crates/css/src/colors.rt is generated from csswg-drafts fbcb8f4a's CSS Color 4"
