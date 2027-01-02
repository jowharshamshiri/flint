#!/bin/bash
# Checks what neither rack nor Bazel says of the crates that rack builds (docs/rack.md), the members of rack-workspace.toml.
#
#   tests/deps/members_test.sh
#
# It fails, naming the crate and the file, unless:
#   - each folder with a rack.toml is a member: `rack build --all` would leave another out without a word;
#   - REPO.bazel ignores each member's folder: otherwise //... builds the crate a second time, as a package of flint's own. Of crates/flint it
#     ignores src/ alone, since flint's Bazel builds the native programs that lie beside it;
#   - flint's supervisor, which reads no page, names none of the crates that do: flint_font, flint_js and flint_webapi;
#   - crates/flint/native/sources.txt is what scripts/native-sources.sh writes from deps.lock;
#   - each crate has in its rack.toml every other that its code names: flint's Bazel is told the crates of a program by itself, so its builds and
#     their tests pass without one, and only the program's proof stops at it. What Bazel is told of a program is what its code names;
#   - only crates/js and tests/fuzz name a crate below crates/js. The BUILD.bazel that rack writes lets every crate use it.

set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
need git jq
need_rack
cd "$FLINT_ROOT"
export LC_ALL=C

members=$(rack --offline --json deps | jq -er 'select(.type == "result") | .result.members[] | "\(.folder)\t\(.name)"') ||
  fail "rack.lock does not give the workspace's members: rack deps says why"
problems=$(
  comm -23 <(git ls-files --cached --others --exclude-standard -- '*rack.toml' | sed 's|/*rack\.toml$||' | sort) <(cut -f 1 <<< "$members" | sort) |
    sed 's|$|: has a rack.toml, but is no member of rack-workspace.toml|'
  while IFS=$'\t' read -r folder name; do
    ignored=$folder
    [ "$folder" != crates/flint ] || ignored=crates/flint/src
    grep -qxF "    \"$ignored\"," REPO.bazel || echo "$folder: REPO.bazel does not ignore this member's folder"
    [[ $folder == crates/js/* ]] || continue
    git grep --untracked -lE "@$name//|^$name = " -- '*BUILD.bazel' '*.bzl' '*rack.toml' | grep -vE '^(crates/js|tests/fuzz)/' |
      sed "s|\$|: names $name, which only crates/js and tests/fuzz use|" || true
  done <<< "$members"
  supervisor=crates/flint/src/bin/flint_supervisor
  [ -f "$supervisor/main.rt" ] || echo "$supervisor: has no main.rt"
  # What a comment says takes nothing in.
  grep -rnE '\bflint_(font|js|webapi)::|\bRattle\.flint_(font|js|webapi)\b' "$supervisor" | grep -vE '^[^:]+:[0-9]+:[[:space:]]*(//|--)' |
    sed 's|$|: the supervisor takes in what reads pages|' || true
  # The crates and cans that there are, but for the standard library.
  all=$({ cut -f 2 <<< "$members"; jq -r '.cans[].name' rack.lock; } | sort -u | paste -sd '|')
  # named FOLDER: the crates that the code below FOLDER names, by a `use` or, as no module of ours is called so, by a path of flint's own.
  named() {
    find "$1" -name '*.rt' -print0 | xargs -0 sed -E 's|^[[:space:]]*//.*||' |
      grep -oE "^[[:space:]]*(pub )?use ($all)\b|\bflint_[a-z_]+::" | sed -E 's/^.*use //; s/:://' | sort -u
  }
  while IFS=$'\t' read -r folder name; do
    [ -d "$folder/src" ] || continue
    own=$(find "$folder/src" -name '*.rt' | sed -E 's|.*/||; s|\.rt$||' | sort -u)
    comm -23 <(named "$folder/src" | grep -vxF "$name") <({ sed -nE 's/^([a-z0-9_]+) = .*/\1/p' "$folder/rack.toml"; echo "$own"; } | sort -u) |
      sed "s|^|$folder: its code names a crate that its rack.toml does not: |"
  done <<< "$members"
  for program in crates/flint/src/bin/*/; do
    program=$(basename "$program")
    told=$(sed -n "/^    name = \"$program\",/,/^)/p" MODULE.bazel | sed -nE 's/^        "([a-z0-9_]+)",$/\1/p' | sort)
    diff <(named "crates/flint/src/bin/$program") <(echo "$told") |
      sed -nE "s/^< (.*)/MODULE.bazel: $program names \1, which it is not told/p; s/^> (.*)/MODULE.bazel: $program is told \1, which it does not name/p" || true
  done
  scripts/native-sources.sh --check 2>&1 > /dev/null | sed 's|^error: ||' || true
)
[ -z "$problems" ] || fail "the crates that rack builds:
$problems"
echo "crates that rack builds, each where it has to be: $(cut -f 1 <<< "$members" | paste -sd " ")"
