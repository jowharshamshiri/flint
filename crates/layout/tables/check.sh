#!/bin/bash
# Checks that crates/layout/src/casing.rt is what crates/layout/tables/casing.py makes from deps.lock's files, and
# crates/layout/src/grapheme_cases.rt what crates/layout/tables/grapheme_cases.py makes from GraphemeBreakTest.txt:
# check.sh PYTHON CASING TABLES CASES_SCRIPT CASES GRAPHEME_TEST UNICODE_DATA SPECIAL_CASING PROP_LIST WORD_BREAK
# CSS_TEXT_3 ITALIC SCRIPTS EAST_ASIAN_WIDTH EMOJI_DATA GRAPHEME_BREAK DERIVED_CORE_PROPERTIES SCRIPT_EXTENSIONS
# PROPERTY_VALUE_ALIASES, each a runfiles path.
set -euo pipefail
runfiles=${RUNFILES_DIR:-$0.runfiles}
path() { echo "$runfiles/$1"; }
python=$(path "$1")
casing=$(path "$2")
tables=$(path "$3")
cases_script=$(path "$4")
cases=$(path "$5")
grapheme_test=$(path "$6")
shift 6
inputs=()
for input in "$@"; do
  inputs+=("$(path "$input")")
done
generated=$(mktemp "${TEST_TMPDIR:-/tmp}/casing.XXXXXX")
"$python" -I "$casing" "${inputs[@]}" > "$generated"
if ! cmp -s "$generated" "$tables"; then
  echo "crates/layout/src/casing.rt is not what crates/layout/tables/casing.py makes from deps.lock's files:" >&2
  diff "$generated" "$tables" | head -n 20 >&2
  exit 1
fi
# math-auto's table is MathML Core's Appendix C.1, which has no U+1D6A6, not UnicodeData.txt's <font> decompositions
# named MATHEMATICAL ITALIC, which map U+1DF95 to it.
italic=$(sed -n '/^pub const ITALIC_FROM/,/^];/p; /^pub const ITALIC_TO/,/^];/p' "$generated")
[ -n "$italic" ] || { echo "casing.rt has no ITALIC_FROM or ITALIC_TO" >&2; exit 1; }
if grep -qwE '120486|122773' <<< "$italic"; then
  echo "casing.rt's italic mappings have U+1D6A6 or U+1DF95, which MathML Core's Appendix C.1 does not" >&2
  exit 1
fi
generated_cases=$(mktemp "${TEST_TMPDIR:-/tmp}/grapheme_cases.XXXXXX")
"$python" -I "$cases_script" "$grapheme_test" > "$generated_cases"
if ! cmp -s "$generated_cases" "$cases"; then
  echo "crates/layout/src/grapheme_cases.rt is not what crates/layout/tables/grapheme_cases.py makes from GraphemeBreakTest.txt:" >&2
  diff "$generated_cases" "$cases" | head -n 20 >&2
  exit 1
fi
echo "crates/layout/src/casing.rt and grapheme_cases.rt are generated from deps.lock's Unicode 18.0.0 files, CSS Text 3 and MathML Core"
