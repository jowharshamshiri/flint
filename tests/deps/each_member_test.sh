#!/bin/bash
# Shows that each_member (scripts/lib.sh) has rack do its command for every member of rack-workspace.toml once, after all that the member and its
# tests use, that it ends at the first that fails, with its name, and that it fails if rack does not say the members.
#
#   tests/deps/each_member_test.sh
#
# rack itself says the members and what each uses. A program in its place writes down what it is asked to build, and builds nothing.
set -euo pipefail
source "$(dirname "$0")/../../scripts/lib.sh"
need jq tsort
need_rack

scratch=$(mktemp -d "${TMPDIR:-/tmp}/flint-members.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
rack=$(command -v rack)
(cd "$FLINT_ROOT" && "$rack" --offline --json deps) > "$scratch/deps"
mkdir "$scratch/bin"
cat > "$scratch/bin/rack" <<R
#!/bin/bash
[ "\$*" != "--offline --json deps" ] || { [ -z "\${NO_DEPS:-}" ] || exit 1; exec "$rack" "\$@"; }
echo "\$*" >> "$scratch/asked"
[ "\$*" != "build --member \${FAILS:-}" ]
R
chmod 755 "$scratch/bin/rack"
export PATH=$scratch/bin:$PATH

each_member build > /dev/null
jq -r 'select(.type == "result") | .result.members[].name' "$scratch/deps" | sort > "$scratch/members"
sed -n 's/^build --member //p' "$scratch/asked" > "$scratch/built"
[ "$(wc -l < "$scratch/asked")" = "$(wc -l < "$scratch/built")" ] || fail "rack was asked for more than to build members: $(cat "$scratch/asked")"
sort "$scratch/built" | cmp - "$scratch/members" || fail "not every member was built once: $(paste -sd ' ' "$scratch/built")"
late=$(jq -r --rawfile built "$scratch/built" 'select(.type == "result") | ($built | split("\n") | map(select(. != ""))) as $order |
  .result.members[] | .name as $name | (.dependencies + .testDependencies | keys[]) as $used |
  select(($order | index($used)) as $at | $at != null and $at > ($order | index($name))) | "\($name) before \($used), which it uses"' "$scratch/deps")
[ -z "$late" ] || fail "built in the wrong order: $late"
echo "each member is built once, after what it uses: $(paste -sd ' ' "$scratch/built")"

# One in the middle, so that there are members before it and after it.
export FAILS
FAILS=$(sed -n "$(($(wc -l < "$scratch/built") / 2))p" "$scratch/built")
rm "$scratch/asked"
! said=$(each_member build 2>&1) || fail "$FAILS failed, and each_member did not"
grep -q "for the member $FAILS," <<< "$said" || fail "$FAILS failed, and the message does not name it: $said"
[ "$(tail -n 1 "$scratch/asked")" = "build --member $FAILS" ] || fail "$FAILS failed, and more were built: $(paste -sd ';' "$scratch/asked")"
echo "ended at the member that failed: $(tail -n 1 <<< "$said")"

# As a person's own shell calls it (docs/rack.md), where a pipe ends as its last command does.
rm "$scratch/asked"
! said=$(set +o pipefail; NO_DEPS=1 FAILS='' each_member build 2>&1) || fail "rack did not say the members, and each_member did not fail"
grep -q "rack.lock does not give an order" <<< "$said" || fail "rack did not say the members, and the message does not say so: $said"
[ ! -e "$scratch/asked" ] || fail "rack did not say the members, and some were built: $(paste -sd ';' "$scratch/asked")"
echo "failed without rack's members: $(tail -n 1 <<< "$said")"
