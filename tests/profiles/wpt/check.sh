#!/bin/bash
# Checks that html-dom.json is what generate.py makes from deps.lock's WPT snapshot and html-dom.rules.json:
# check.sh PYTHON GENERATE RULES MANIFEST SOURCEFILE, each a runfiles path. SOURCEFILE is the snapshot's
# tools/manifest/sourcefile.py, which locates the snapshot's root.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
wpt=$(dirname "$(dirname "$(dirname "$(path "$5")")")")
"$(path "$1")" -I "$(path "$2")" --check "$wpt" "$(path "$3")" "$(path "$4")"
echo "tests/profiles/wpt/html-dom.json is the frozen manifest of WPT 6b199f22 under html-dom.rules.json"
