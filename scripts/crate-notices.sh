#!/bin/bash
# Writes LICENSE and NOTICE of each crate in crates/ and tests/support/, whose can has to hold them (docs/rack.md): flint's licence, and what
# THIRD-PARTY-NOTICES.md says of the crate's files that come from others' work, with the licence of each.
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
# with its licence's text; nothing if there is none.
notice() {
  awk -v crate="$1/" '
    function finish(  line) {
      if (files == "") return
      print "\n---\n\n" title "\n\n" said files
      if (after != "") print after
      if (text == "") { print "error: \"" title "\" names no licence text" > "/dev/stderr"; exit 1 }
      print ""
      while ((getline line < text) > 0) print line
      close(text)
    }
    /^## / { finish(); title = substr($0, 4); said = files = after = text = ""; listing = 0; next }
    title == "" { next }
    /^- Licence: / { match($0, /\((licenses|crates\/flint\/resources\/fonts)\/[^)]*\)/); text = substr($0, RSTART + 1, RLENGTH - 2) }
    /^- (Files|Unchanged copies)/ { listing = 1; said = said $0 "\n"; next }
    /^  - `/ && listing { split($0, part, "`"); if (index(part[2], crate) == 1 && substr(part[2], length(crate) + 1) ~ /^(src|specs|proofs|lemmas|native|resources)\//) { sub(crate, ""); files = files $0 "\n" } next }
    listing && $0 != "" { after = after "\n" $0; next }
    !listing && $0 != "" { said = said $0 "\n" }
    END { finish() }
  ' THIRD-PARTY-NOTICES.md | sed -E 's/\[((licenses|crates\/flint\/resources)\/[^]]*)\]\([^)]*\)/the text below/g'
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
  [ ! -s "$scratch/of" ] || {
    printf '%s\nCopyright 2026 The flint contributors\n\nThis %s is under the Apache License 2.0, which LICENSE holds. The files that are named here come from the work of others.\n' "$name" "$kind"
    cat "$scratch/of"
  } > "$scratch/new/NOTICE"
  for file in LICENSE NOTICE; do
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
