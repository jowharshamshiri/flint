#!/bin/bash
# Writes what each crate in crates/ and tests/support/ says of its licences, which its can has to (docs/rack.md), from THIRD-PARTY-NOTICES.md:
#   - `license` in its rack.toml: flint's Apache-2.0, AND that of each file of the crate that comes from others' work. The W3C's licences of 2023
#     have no identifier that rack takes, so NOTICE alone names them;
#   - LICENSE, flint's, and LICENSE-ID, the text of each further one;
#   - NOTICE, what the document says of those files, with the licences as their sources publish them.
#
#   scripts/crate-notices.sh
#   scripts/crate-notices.sh --check    fails, naming the file, where one is not what it would write
set -euo pipefail
source "$(dirname "$0")/lib.sh"
case "$*" in '' | --check) ;; *) fail "usage: scripts/crate-notices.sh [--check]" ;; esac
cd "$FLINT_ROOT"
scratch=$(mktemp -d "${TMPDIR:-/tmp}/crate-notices.XXXXXX")
trap 'rm -rf "$scratch"' EXIT

# notice CRATE: the sections of THIRD-PARTY-NOTICES.md that list files of the folder CRATE, with those files alone, by their paths in it, and each
# with its licence's text; nothing if there is none. It writes the licences to $scratch/licences: ID<TAB>TEXT.
notice() {
  : > "$scratch/licences"
  awk -v crate="$1/" -v licences="$scratch/licences" '
    function finish(  line) {
      if (files == "") return
      print "\n---\n\n" title "\n\n" said files
      if (after != "") print after
      if (text == "") { print "error: \"" title "\" names no licence text" > "/dev/stderr"; exit 1 }
      print licence "\t" text >> licences
      print ""
      while ((getline line < text) > 0) print line
      close(text)
    }
    /^## / { finish(); title = substr($0, 4); said = files = after = text = ""; listing = 0; next }
    title == "" { next }
    /^- Licence: / { licence = $3; sub(/[,.]$/, "", licence); match($0, /\((licenses|crates\/flint\/resources\/fonts)\/[^)]*\)/); text = substr($0, RSTART + 1, RLENGTH - 2) }
    /^- (Files|Unchanged copies)/ { listing = 1; said = said $0 "\n"; next }
    /^  - `/ && listing { split($0, part, "`"); if (index(part[2], crate) == 1 && substr(part[2], length(crate) + 1) ~ /^(src|specs|proofs|lemmas|native|resources)\//) { sub(crate, ""); files = files $0 "\n" } next }
    listing && $0 != "" { after = after "\n" $0; next }
    !listing && $0 != "" { said = said $0 "\n" }
    END { finish() }
  ' THIRD-PARTY-NOTICES.md | sed -E 's/\[((licenses|crates\/flint\/resources)\/[^]]*)\]\([^)]*\)/the text below/g'
}

# licence_text ID < TEXTS: the text of the licence ID, from the files of it that TEXTS lists. A licence file may hold nothing but licences that
# rack knows. Of the BSD licence, two sources publish more than that: the WHATWG with CC-BY-4.0 before it, and Ecma, which words two of its sentences
# in its own way. So LICENSE-BSD-3-Clause has the copyright line of each source above the common text, and NOTICE theirs as they are.
licence_text() {
  local texts
  mapfile -t texts
  if [ "$1" = BSD-3-Clause ]; then
    grep -hm1 '^Copyright' "${texts[@]}"
    echo
    sed -n '/^Redistribution and use/,$p' licenses/web-platform-tests.txt
  else
    awk 'FNR == 1 && NR > 1 { print "" } { print }' "${texts[@]}"
  fi
}

changed=()
while IFS= read -r manifest; do
  kind=library
  ! grep -qx 'kind = "bin"' "$manifest" || kind=program
  crate=${manifest%/rack.toml} name=$(sed -En 's/^name = "([^"]+)"$/\1/p' "$manifest")
  rm -rf "$scratch/new"
  mkdir "$scratch/new"
  cp LICENSE "$scratch/new/LICENSE"
  notice "$crate" > "$scratch/of"
  mapfile -t licences < <(cut -f 1 "$scratch/licences" | grep -vxE 'Apache-2\.0|W3C-(Software|Document)-2023' | LC_ALL=C sort -u)
  for licence in "${licences[@]}"; do
    awk -F '\t' -v licence="$licence" '$1 == licence { print $2 }' "$scratch/licences" | licence_text "$licence" > "$scratch/new/LICENSE-$licence"
  done
  [ ! -s "$scratch/of" ] || {
    printf '%s\nCopyright 2026 The flint contributors\n\nThis %s is under the Apache License 2.0, which LICENSE holds. The files that are named here come from the work of others,\neach under the licence that is named with it.\n' "$name" "$kind"
    cat "$scratch/of"
  } > "$scratch/new/NOTICE"
  sed "s/^license = .*/license = \"$(printf '%s' Apache-2.0 "${licences[@]/#/ AND }")\"/" "$manifest" > "$scratch/new/rack.toml"
  # Those that the crate has and those that it is to have.
  mapfile -t files < <({ ls "$scratch/new"; find "$crate" -maxdepth 1 -name 'LICENSE*' -printf '%f\n'; echo NOTICE; } | sort -u)
  for file in "${files[@]}"; do
    if [ -f "$scratch/new/$file" ]; then
      ! cmp -s "$scratch/new/$file" "$crate/$file" || continue
      [ "$*" = --check ] || install -m 644 "$scratch/new/$file" "$crate/$file"
    else
      [ -f "$crate/$file" ] || continue
      [ "$*" = --check ] || rm "$crate/$file"
    fi
    changed+=("$crate/$file")
  done
done < <(git ls-files --cached --others --exclude-standard 'crates/*rack.toml' 'tests/support/*rack.toml')
[ ${#changed[@]} = 0 ] || [ "$*" != --check ] || fail "not what THIRD-PARTY-NOTICES.md and LICENSE give: ${changed[*]}. Run scripts/crate-notices.sh"
echo "the licences and notices of the crates in crates/ and tests/support/: ${#changed[@]} files written"
