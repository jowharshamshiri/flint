#!/bin/bash
# Checks that a frozen WPT manifest is what generate.py makes from deps.lock's WPT snapshot and its rules file:
# check.sh PYTHON GENERATE RULES MANIFEST SOURCEFILE, each a runfiles path. SOURCEFILE is the snapshot's
# tools/manifest/sourcefile.py, which locates the snapshot's root.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
wpt=$(dirname "$(dirname "$(dirname "$(path "$5")")")")
"$(path "$1")" -I "$(path "$2")" --check "$wpt" "$(path "$3")" "$(path "$4")"
echo "$(basename "$4") is the frozen manifest of WPT 6b199f22 under $(basename "$3")"
