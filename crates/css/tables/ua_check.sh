#!/bin/bash
# Checks that crates/css/src/ua.rt is what crates/css/tables/ua.py makes from the HTML Standard's source in deps.lock's
# whatwg-html snapshot: ua_check.sh PYTHON GENERATE UA SOURCE, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/ua.XXXXXX")
"$(path "$1")" -I "$(path "$2")" "$(path "$4")" > "$generated"
if ! cmp -s "$generated" "$(path "$3")"; then
  echo "crates/css/src/ua.rt is not what crates/css/tables/ua.py makes from the HTML Standard:" >&2
  diff "$generated" "$(path "$3")" | head -n 20 >&2
  exit 1
fi
echo "crates/css/src/ua.rt is generated from whatwg-html da203584's Rendering section"
