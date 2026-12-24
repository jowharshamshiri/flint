#!/bin/bash
# Links flint's native programs again, with another glibc or FriBidi than the release's: README.md says how.
#
#   relink.sh OUT [CC]
#
# OUT is a folder for the programs, by their paths in flint's package; CC a compiler that links x86-64 Linux programs statically with the
# C library that they are to have, gcc by default. It has to link with GNU ld 2.45 or later: the objects hold a relocation on `push`
# (R_X86_64_GOTPCRELX) that an older one turns into a call without a word, and the programs then crash.
set -euo pipefail
[ $# -ge 1 ] && [ $# -le 2 ] || { echo "usage: relink.sh OUT [CC]" >&2; exit 2; }
mkdir -p "$1"
out=$(cd "$1" && pwd) cc=${2:-gcc}
linker=$("$cc" -Wl,--version 2> /dev/null) || { echo "relink.sh: $cc does not link" >&2; exit 1; }
linker=${linker%%$'\n'*}
[[ $linker =~ ^GNU\ ld\ .*\ ([0-9]+)\.([0-9]+)[^\ ]*$ ]] && ((BASH_REMATCH[1] > 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] >= 45))) ||
  { echo "relink.sh: $cc links with \"$linker\", and flint's objects need GNU ld 2.45 or later" >&2; exit 1; }
cd "$(dirname "${BASH_SOURCE[0]}")"
while IFS=$'\t' read -r -a parts; do
  program=$out/${parts[0]}
  mkdir -p "$(dirname "$program")"
  "$cc" -static "${parts[@]:1}" -o "$program"
  echo "linked ${parts[0]}"
done < programs.tsv
