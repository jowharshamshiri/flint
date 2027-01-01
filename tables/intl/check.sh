#!/bin/bash
# Checks that crates/flint/resources/intl.dat is what tables/intl/generate.py makes from deps.lock's Time Zone Database and CLDR:
# check.sh PYTHON GENERATE LANGUAGES ZONES CLDR DATA, each a runfiles path, ZONES a tar of what zones.sh makes.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
work=$(mktemp -d "${TEST_TMPDIR:-/tmp}/intl.XXXXXX")
mkdir "$work/zones"
tar -xf "$runfiles/$4" -C "$work/zones"
"$runfiles/$1" -I "$runfiles/$2" "$runfiles/$3" "$work/zones" "$runfiles/$5" > "$work/intl.dat"
if ! cmp "$work/intl.dat" "$runfiles/$6"; then
  echo "crates/flint/resources/intl.dat is not what tables/intl/generate.py makes from deps.lock's sources. It makes $work/intl.dat" >&2
  exit 1
fi
echo "crates/flint/resources/intl.dat is generated from deps.lock's Time Zone Database and CLDR"
