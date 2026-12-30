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
  grep -rnE '\bflint_(font|js|webapi)::|\bRattle\.flint_(font|js|webapi)\b' "$supervisor" | sed 's|$|: the supervisor takes in what reads pages|' || true
  scripts/native-sources.sh --check 2>&1 > /dev/null | sed 's|^error: ||' || true
)
[ -z "$problems" ] || fail "the crates that rack builds:
$problems"
echo "crates that rack builds, each where it has to be: $(cut -f 1 <<< "$members" | paste -sd " ")"
