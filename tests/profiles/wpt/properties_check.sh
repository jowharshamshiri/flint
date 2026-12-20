#!/bin/bash
# Checks that css-properties.json lists the css crate's properties, units and layout keywords: properties_check.sh
# PYTHON SCRIPT PROPS_RT SHORTHAND_RT VALUES_RT GRAMMAR_RT FILE, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
"$(path "$1")" -I "$(path "$2")" --check "$(path "$3")" "$(path "$4")" "$(path "$5")" "$(path "$6")" "$(path "$7")"
echo "$(basename "$7") lists the css crate's longhands, shorthands, aliases, units and layout keywords"
