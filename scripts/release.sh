#!/bin/bash
# Gives flint the version VERSION: writes it to bazel/release.bzl, and in place of the one before it wherever else it is said, which
# tests/release/release_test.sh checks.
#
#   scripts/release.sh VERSION
#
# What is made from the version follows it: rack.lock and the files that rack writes.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
[ $# = 1 ] && [[ $1 =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "usage: scripts/release.sh VERSION, such as 0.1106.90194"
need git
need_rack
cd "$FLINT_ROOT"
before=$(release_version)
mapfile -t files < <(git grep -lwE -e "v?${before//./\\.}" -- bazel/release.bzl schemas docs crates/flint/docs crates/flint/rack.toml crates/flint/src/bin/flint_{supervisor,worker}/release.rt)
for file in bazel/release.bzl schemas/wire-v1.json crates/flint/rack.toml crates/flint/src/bin/flint_{supervisor,worker}/release.rt; do
  [[ " ${files[*]} " = *" $file "* ]] || fail "$file does not say $before, the version of bazel/release.bzl"
done
sed -i -E "s/\b(v?)${before//./\\.}\b/\1$1/g" "${files[@]}"
rack lock
echo "flint $1, no longer $before, in ${files[*]}"
