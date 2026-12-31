#!/bin/bash
# Checks that THIRD-PARTY-NOTICES.md lists every file of the checkout that derives from outside code or data.
#
#   tests/notices/notices_test.sh [NOTICES]
#
# NOTICES is the document to check in place of THIRD-PARTY-NOTICES.md. The check fails, naming the file or the entry, unless:
#   - every generated table is listed: a file whose head says that a script of tables/, crates/ or tests/ generates it, and a
#     file that a script of tables/ says it writes;
#   - every listed file exists, and its head says "Derived from SOURCE (LICENCE): TEXT." for each source that lists it,
#     but for unchanged copies; and every file that says so is listed under that source;
#   - every licence text that the document names is in licenses/, and every text there is named;
#   - the downloaded inputs are deps.lock's entries but those of origin toolchain, with their kinds and licences, and the cans of
#     rack.lock, each with the licence of its rack.toml, after which a row may say more;
#   - each crate in crates/ and tests/support/ has the licence files, the NOTICE and the `license` that scripts/crate-notices.sh makes from the document.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
need git jq awk
notices=$(realpath "${1:-$FLINT_ROOT/THIRD-PARTY-NOTICES.md}")
cd "$FLINT_ROOT"
[ -f "$notices" ] || fail "there is no $notices"
scratch=$(mktemp -d "${TMPDIR:-/tmp}/notices.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
export LC_ALL=C

git ls-files -z --cached --others --exclude-standard | while IFS= read -r -d '' file; do
  [ ! -f "$file" ] || printf '%s\0' "$file"
done > "$scratch/files"

# What the document lists: FILE<TAB>LINE, LINE being what the file's head has to say, or "copy" for an unchanged copy.
awk -v OFS='\t' '
  /^## / { source = substr($0, 4); licence = text = ""; copies = 0 }
  source == "Downloaded inputs" { next }
  /^- Licence: / { licence = $3; sub(/[,.]$/, "", licence); match($0, /\(licenses\/[^)]*\)/); text = substr($0, RSTART + 1, RLENGTH - 2) }
  /^- Unchanged copies:/ { copies = 1 }
  /^  - `/ { split($0, part, "`"); print part[2], copies ? "copy" : "Derived from " source " (" licence "): " text "." }
' "$notices" | sort > "$scratch/listed"
[ -s "$scratch/listed" ] || fail "$notices lists no file"

# What the files' heads say: FILE<TAB>LINE, and the files whose heads name the script that generates them.
xargs -0 awk -v OFS='\t' -v said="$scratch/said.unsorted" -v made="$scratch/made.unsorted" '
  function finish() {
    if (name ~ /\.(py|sh|bzl|bazel|md)$/) return
    if (head ~ /([Gg]enerated|[Ww]ritten)[ _]by"?:? "?((crates|tables|tests)\/[^ ]*|manifest)\.py/) print name >> made
  }
  BEGIN { printf "" >> said; printf "" >> made }
  FNR == 1 { if (name != "") finish(); name = FILENAME; head = "" }
  FNR > 60 { nextfile }
  { line = $0; sub(/^[ \t]*(\/\/!?|#) ?/, "", line); head = head " " line }
  match($0, /Derived from [^"]* \([^()]*\): licenses\/[^ "]*\.txt\./) && name !~ /\.(py|sh|md)$/ { print name, substr($0, RSTART, RLENGTH) >> said }
  END { finish() }
' < "$scratch/files"
sort "$scratch/said.unsorted" > "$scratch/said"

# The files that the scripts of tables/ say they write.
tr '\0' '\n' < "$scratch/files" | grep -E '^tables/[^/]*/[^/]*\.py$' | xargs sed -nE 's/^"""Writes (crates\/[^ ,:]*\.rt).*/\1/p' >> "$scratch/made.unsorted"
sort -u "$scratch/made.unsorted" > "$scratch/made"
[ -s "$scratch/made" ] || fail "no generated table was found, so this check reads the heads wrongly"

problems=$scratch/problems
cut -f 1 "$scratch/listed" | sort -u > "$scratch/listed.files"
comm -23 "$scratch/made" "$scratch/listed.files" | sed 's/$/: a generated table that the notices do not list/' > "$problems"
while IFS=$'\t' read -r file line; do
  if [ ! -f "$file" ]; then
    echo "$file: listed, but there is no such file"
  elif [ "$line" != copy ] && ! grep -qxF "$file"$'\t'"$line" "$scratch/said"; then
    echo "$file: its head does not say \"$line\""
  fi
done < "$scratch/listed" >> "$problems"
comm -13 "$scratch/listed" "$scratch/said" | sed 's/\t/: not listed under the source that its head names: /' >> "$problems"

{ grep -oE '\(licenses/[^)]*\)' "$notices" || true; } | tr -d '()' | sort -u > "$scratch/texts"
find licenses -name '*.txt' | sort > "$scratch/texts.here"
comm -23 "$scratch/texts" "$scratch/texts.here" | sed 's/$/: named by the notices, but there is no such licence text/' >> "$problems"
comm -13 "$scratch/texts" "$scratch/texts.here" | sed 's/$/: a licence text that the notices do not name/' >> "$problems"

lock -r '.entries[] | select(.origin != "toolchain") | "| `\(.name)` | \(.kind) | \(.license) |"' | sort > "$scratch/locked"
awk '/^## / { on = $0 == "## Downloaded inputs" } on && /^\| `/' "$notices" | sort > "$scratch/inputs"
cans=$(locked_cans)
check_cans
while IFS=$'\t' read -r name _; do
  [ -n "$name" ] || continue
  licence=$(sed -En 's/^license = "([^"]+)"$/\1/p' "$CANS/$name/rack.toml")
  row="| \`$name\` | can | $licence"
  echo "$row |" >> "$scratch/locked"
  # What a row says after the licence, as that a part is another's, is left out of the comparison.
  awk -v row="$row" 'index($0, row ", ") == 1 { $0 = row " |" } { print }' "$scratch/inputs" > "$scratch/inputs.short"
  mv "$scratch/inputs.short" "$scratch/inputs"
done <<< "$cans"
sort -o "$scratch/locked" "$scratch/locked"
sort -o "$scratch/inputs" "$scratch/inputs"
comm -23 "$scratch/locked" "$scratch/inputs" | sed 's/^/deps.lock or rack.lock has an input that the notices do not: /' >> "$problems"
comm -13 "$scratch/locked" "$scratch/inputs" | sed 's/^/the notices have an input that neither deps.lock nor rack.lock has: /' >> "$problems"

"$FLINT_ROOT/scripts/crate-notices.sh" --check > /dev/null 2> "$scratch/crates" || cat "$scratch/crates" >> "$problems"

if [ -s "$problems" ]; then
  cat "$problems" >&2
  fail "THIRD-PARTY-NOTICES.md and the files of the checkout do not agree"
fi
echo "the notices list $(wc -l < "$scratch/listed.files") derived files, $(wc -l < "$scratch/made") of them generated tables, and $(wc -l < "$scratch/inputs") downloaded inputs"
